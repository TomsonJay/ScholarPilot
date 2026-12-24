"""
ScholarPilot 统一大模型 API 调用客户端（工程化升级版）
同时兼容：
1. DeepSeek 官方（OpenAI Chat Completions 规范）
2. Google Gemini 官方（Gemini generateContent / streamGenerateContent 原生接口，支持多模态识图）
3. 各类 OpenAI 兼容服务/中转站（Kimi、智谱、硅基流动、ChatGPT 等）

升级能力：
- 透明解密存储在 SQLite 里的加密 API Key；
- 瞬时限流（429）或服务端抖动（500/502/503/504/超时）自动指数退避重试；
- 支持备用模型列表自动接力（主模型挂掉自动切备胎）；
- 支持 SSE 流式输出（打字机效果）。
"""

import asyncio
from collections.abc import AsyncIterator
import json
import re
import sqlite3
from typing import Any

import httpx

from app.logger import get_logger
from app.security import decrypt_secret

logger = get_logger("llm_client")

# 遇到临时限流或上游短暂抖动时自动重试的 HTTP 状态码
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_RETRY_BACKOFF_SECONDS = (1.0, 2.5)


class LLMError(Exception):
    """大模型调用过程中的友好中文异常，方便接口层直接返回给前端展示。"""


def _record_usage(
    provider: str,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    scene: str = "general",
) -> None:
    """将每次真实 LLM 调用的 Token 消耗记入 SQLite 账本（失败记入日志但不阻断主流程）。"""
    try:
        from app.database import db_session, now_iso

        p_tok = max(0, int(prompt_tokens or 0))
        c_tok = max(0, int(completion_tokens or 0))
        t_tok = max(p_tok + c_tok, int(total_tokens or 0))
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO llm_usage_logs (
                    provider, model_name, scene, prompt_tokens, completion_tokens, total_tokens, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (provider, model_name, scene or "general", p_tok, c_tok, t_tok, now_iso()),
            )
    except Exception as exc:
        logger.warning("记录 LLM Token 消耗失败（scene=%s）：%s", scene, exc)


def select_candidate_profiles(
    conn: sqlite3.Connection,
    preferred_role: str = "fast",
    require_vision: bool = False,
) -> list[dict[str, Any]]:
    """
    按优先级排序返回全部可用的大模型配置列表（第一条为首选，其余作自动备用接力）。
    所有返回的 profile 会提前完成 api_key 透明解密，方便调用方尽早释放数据库连接后再 await。
    """
    rows = conn.execute(
        """
        SELECT * FROM llm_profiles
        WHERE is_active = 1 AND TRIM(api_key) != ''
        ORDER BY updated_at DESC, id DESC
        """
    ).fetchall()

    profiles: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["api_key"] = decrypt_secret(str(d.get("api_key") or "")).strip()
        if d["api_key"]:
            profiles.append(d)

    if not profiles:
        raise LLMError("尚未配置可用的大模型 API Key，请先到【模型与设置】填写 DeepSeek 或 Gemini 的 Key。")

    # 若要求识图，优先把支持视觉的模型排在前面（仍保留其他模型做兜底或报错参考）
    if require_vision:
        vision_profiles = [p for p in profiles if p.get("supports_vision")]
        if vision_profiles:
            others = [p for p in profiles if not p.get("supports_vision")]
            profiles = vision_profiles + others

    # 按角色打分排序：exact role > both > others，同级保持最新更新在前
    def _role_rank(p: dict[str, Any]) -> int:
        r_val = p.get("role")
        vis_penalty = 0 if (not require_vision or p.get("supports_vision")) else 10
        if r_val == preferred_role:
            return vis_penalty + 0
        if r_val == "both":
            return vis_penalty + 1
        return vis_penalty + 2

    ordered = sorted(profiles, key=_role_rank)
    return ordered


def select_active_profile(
    conn: sqlite3.Connection,
    preferred_role: str = "fast",
    require_vision: bool = False,
) -> dict[str, Any]:
    """挑选当前最合适的首选已激活大模型配置。"""
    return select_candidate_profiles(conn, preferred_role=preferred_role, require_vision=require_vision)[0]


def has_active_profile(conn: sqlite3.Connection) -> bool:
    """快速检查当前是否至少有一条可用的大模型配置。"""
    rows = conn.execute(
        "SELECT api_key FROM llm_profiles WHERE is_active = 1 AND TRIM(api_key) != ''"
    ).fetchall()
    for r in rows:
        if decrypt_secret(str(r["api_key"] or "")).strip():
            return True
    return False


def _prepare_image_b64(image_base64: str | None, image_mime: str | None) -> tuple[str | None, str | None]:
    """剥离 Data URL 前缀，提取纯 Base64 与 MIME 类型。"""
    clean_b64 = image_base64
    mime = image_mime
    if clean_b64 and "," in clean_b64 and clean_b64.startswith("data:"):
        header, clean_b64 = clean_b64.split(",", 1)
        if not mime and ";" in header:
            mime = header.split(";")[0].replace("data:", "")
    return clean_b64, mime


def _build_openai_request(
    profile: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    clean_b64: str | None,
    image_mime: str | None,
    temperature: float,
    stream: bool = False,
) -> tuple[str, str, dict[str, str], dict[str, Any]]:
    """构建 DeepSeek / OpenAI 兼容接口的请求 URL、模型名、头与载荷。"""
    provider = profile["provider"]
    base_url = profile["base_url"].strip().rstrip("/")
    api_key = decrypt_secret(str(profile["api_key"])).strip()
    model_name = profile["model_name"].strip()

    if provider == "deepseek" and model_name.lower() in ("deepseek-v4.1-flash", "deepseek-v4-flash"):
        model_name = "deepseek-flash"

    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"

    if clean_b64:
        mime = image_mime or "image/png"
        user_content: Any = [
            {"type": "text", "text": user_prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{clean_b64}"}},
        ]
    else:
        user_content = user_prompt

    messages = []
    if system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_content})

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
    }
    if stream:
        payload["stream"] = True
        payload["stream_options"] = {"include_usage": True}
    return url, model_name, headers, payload


async def _call_single_profile_once(
    profile: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    clean_b64: str | None,
    image_mime: str | None,
    temperature: float,
    scene: str,
) -> str:
    """对单个大模型配置执行一次完整调用（不含重试/备胎切换）。"""
    provider = profile["provider"]
    base_url = profile["base_url"].strip().rstrip("/")
    api_key = decrypt_secret(str(profile["api_key"])).strip()
    model_name = profile["model_name"].strip()

    async with httpx.AsyncClient(timeout=60.0, trust_env=True) as client:
        # 分支一：Google Gemini 原生 REST 接口
        if provider == "gemini":
            url = f"{base_url}/models/{model_name}:generateContent?key={api_key}"
            parts: list[dict[str, Any]] = [{"text": user_prompt}]
            if clean_b64:
                parts.append(
                    {
                        "inlineData": {
                            "mimeType": image_mime or "image/png",
                            "data": clean_b64,
                        }
                    }
                )
            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"temperature": temperature},
            }
            if system_prompt.strip():
                payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

            resp = await client.post(url, json=payload)
            _raise_friendly_http_error(resp, "Google Gemini")
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise LLMError("Gemini 未返回有效候选结果，可能触发了安全过滤或输入为空。")
            resp_parts = candidates[0].get("content", {}).get("parts") or []
            text_chunks = [part.get("text", "") for part in resp_parts if "text" in part]
            result = "\n".join(t for t in text_chunks if t).strip()
            if not result:
                raise LLMError("Gemini 返回内容为空。")
            meta = data.get("usageMetadata") or {}
            p_tok = int(meta.get("promptTokenCount") or max(1, (len(system_prompt) + len(user_prompt)) // 2))
            c_tok = int(meta.get("candidatesTokenCount") or max(1, len(result) // 2))
            t_tok = int(meta.get("totalTokenCount") or (p_tok + c_tok))
            _record_usage(provider, model_name, p_tok, c_tok, t_tok, scene=scene)
            return result

        # 分支二：DeepSeek 与标准 OpenAI 兼容接口
        url, real_model, headers, payload = _build_openai_request(
            profile, system_prompt, user_prompt, clean_b64, image_mime, temperature, stream=False
        )
        resp = await client.post(url, headers=headers, json=payload)
        _raise_friendly_http_error(resp, profile.get("name") or provider)
        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise LLMError("模型未返回任何选项内容，请检查模型名称是否正确。")
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "".join(item.get("text", "") for item in content if isinstance(item, dict))
        result = str(content).strip()
        if not result:
            raise LLMError("模型返回内容为空。")
        usage = data.get("usage") or {}
        p_tok = int(usage.get("prompt_tokens") or max(1, (len(system_prompt) + len(user_prompt)) // 2))
        c_tok = int(usage.get("completion_tokens") or max(1, len(result) // 2))
        t_tok = int(usage.get("total_tokens") or (p_tok + c_tok))
        _record_usage(provider, real_model, p_tok, c_tok, t_tok, scene=scene)
        return result


class _RetryableLLMError(LLMError):
    """内部标记：允许指数退避重试的临时网络或 429/5xx 错误。"""


async def _call_profile_with_retry(
    profile: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    clean_b64: str | None,
    image_mime: str | None,
    temperature: float,
    scene: str,
) -> str:
    """对单个模型配置执行带指数退避重试的请求（最多重试 2 次）。"""
    max_attempts = len(_RETRY_BACKOFF_SECONDS) + 1
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        try:
            return await _call_single_profile_once(
                profile, system_prompt, user_prompt, clean_b64, image_mime, temperature, scene
            )
        except _RetryableLLMError as exc:
            last_exc = exc
        except httpx.TimeoutException as exc:
            last_exc = LLMError("请求大模型接口超时（60秒），请检查网络连接或代理设置。")
            logger.warning("模型 %s 第 %d 次请求超时：%s", profile.get("model_name"), attempt + 1, exc)
        except httpx.RequestError as exc:
            last_exc = LLMError(f"无法连接到大模型服务器：{exc}")
            logger.warning("模型 %s 第 %d 次网络异常：%s", profile.get("model_name"), attempt + 1, exc)
        except LLMError:
            # 401/402/404 等明确业务错误不作无意义重试，直接交由上层或切换备用模型
            raise

        if attempt < len(_RETRY_BACKOFF_SECONDS):
            wait_s = _RETRY_BACKOFF_SECONDS[attempt]
            logger.info("准备在 %.1f 秒后重试模型 %s...", wait_s, profile.get("model_name"))
            await asyncio.sleep(wait_s)

    assert last_exc is not None
    raise last_exc


async def call_llm(
    profile: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    image_base64: str | None = None,
    image_mime: str | None = None,
    temperature: float = 0.3,
    scene: str = "general",
    fallback_profiles: list[dict[str, Any]] | None = None,
) -> str:
    """
    向指定配置的大模型发送请求并返回纯文本回复：
    - 内置瞬时限流/超时重试；
    - 当传入 fallback_profiles 且主模型全部重试仍失败时，自动无缝切换备用模型接力！
    """
    clean_b64, mime = _prepare_image_b64(image_base64, image_mime)
    candidates = [profile]
    if fallback_profiles:
        seen_ids = {profile.get("id")}
        for fp in fallback_profiles:
            # 若附带图片，仅接力支持识图的备用模型
            if clean_b64 and not fp.get("supports_vision"):
                continue
            if fp.get("id") not in seen_ids:
                seen_ids.add(fp.get("id"))
                candidates.append(fp)

    last_err: LLMError | None = None
    for idx, cand in enumerate(candidates):
        try:
            if idx > 0:
                logger.warning(
                    "主模型调用失败，自动切换备用模型接力：%s (%s)",
                    cand.get("name") or cand.get("provider"),
                    cand.get("model_name"),
                )
            return await _call_profile_with_retry(
                cand, system_prompt, user_prompt, clean_b64, mime, temperature, scene
            )
        except LLMError as exc:
            last_err = exc
            if idx < len(candidates) - 1:
                continue
            raise

    assert last_err is not None
    raise last_err


async def call_llm_with_fallback(
    profiles: list[dict[str, Any]],
    system_prompt: str,
    user_prompt: str,
    image_base64: str | None = None,
    image_mime: str | None = None,
    temperature: float = 0.3,
    scene: str = "general",
) -> str:
    """传入预先读取好的候选模型列表，自动执行主备接力调用（不占用数据库连接）。"""
    if not profiles:
        raise LLMError("尚未配置可用的大模型 API Key。")
    return await call_llm(
        profiles[0],
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        image_base64=image_base64,
        image_mime=image_mime,
        temperature=temperature,
        scene=scene,
        fallback_profiles=profiles[1:],
    )


async def stream_llm(
    profile: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    image_base64: str | None = None,
    image_mime: str | None = None,
    temperature: float = 0.3,
    scene: str = "general",
) -> AsyncIterator[str]:
    """
    以 SSE 流式增量吐出大模型文本片段（打字机效果），结束时自动记录真实或估算 Token 账单。
    """
    clean_b64, mime = _prepare_image_b64(image_base64, image_mime)
    provider = profile["provider"]
    base_url = profile["base_url"].strip().rstrip("/")
    api_key = decrypt_secret(str(profile["api_key"])).strip()
    model_name = profile["model_name"].strip()

    collected_len = 0
    real_p_tok = 0
    real_c_tok = 0
    real_t_tok = 0

    try:
        async with httpx.AsyncClient(timeout=90.0, trust_env=True) as client:
            if provider == "gemini":
                url = f"{base_url}/models/{model_name}:streamGenerateContent?alt=sse&key={api_key}"
                parts: list[dict[str, Any]] = [{"text": user_prompt}]
                if clean_b64:
                    parts.append({"inlineData": {"mimeType": mime or "image/png", "data": clean_b64}})
                payload: dict[str, Any] = {
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": temperature},
                }
                if system_prompt.strip():
                    payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

                async with client.stream("POST", url, json=payload) as resp:
                    if not resp.is_success:
                        await resp.aread()
                        _raise_friendly_http_error(resp, "Google Gemini")
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        meta = chunk.get("usageMetadata") or {}
                        if meta:
                            real_p_tok = int(meta.get("promptTokenCount") or real_p_tok)
                            real_c_tok = int(meta.get("candidatesTokenCount") or real_c_tok)
                            real_t_tok = int(meta.get("totalTokenCount") or real_t_tok)
                        for cand in chunk.get("candidates") or []:
                            for part in (cand.get("content") or {}).get("parts") or []:
                                txt = part.get("text") or ""
                                if txt:
                                    collected_len += len(txt)
                                    yield txt
            else:
                url, real_model, headers, payload = _build_openai_request(
                    profile, system_prompt, user_prompt, clean_b64, mime, temperature, stream=True
                )
                model_name = real_model
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if not resp.is_success:
                        await resp.aread()
                        _raise_friendly_http_error(resp, profile.get("name") or provider)
                    async for raw_line in resp.aiter_lines():
                        line = raw_line.strip()
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        usage = chunk.get("usage") or {}
                        if usage:
                            real_p_tok = int(usage.get("prompt_tokens") or real_p_tok)
                            real_c_tok = int(usage.get("completion_tokens") or real_c_tok)
                            real_t_tok = int(usage.get("total_tokens") or real_t_tok)
                        for ch in chunk.get("choices") or []:
                            delta = ch.get("delta") or {}
                            txt = delta.get("content") or ""
                            if txt:
                                collected_len += len(txt)
                                yield str(txt)
    except LLMError:
        raise
    except httpx.TimeoutException as exc:
        raise LLMError("流式请求大模型接口超时，请检查网络连接或代理设置。") from exc
    except httpx.RequestError as exc:
        raise LLMError(f"无法连接到大模型服务器：{exc}") from exc
    finally:
        if collected_len > 0 or real_t_tok > 0:
            p_tok = real_p_tok or max(1, (len(system_prompt) + len(user_prompt)) // 2)
            c_tok = real_c_tok or max(1, collected_len // 2)
            t_tok = real_t_tok or (p_tok + c_tok)
            _record_usage(provider, model_name, p_tok, c_tok, t_tok, scene=scene)


def _raise_friendly_http_error(resp: httpx.Response, label: str) -> None:
    """将常见 HTTP 错误码翻译成普通用户能一眼看懂的中文排查提示（可重试错误抛 _RetryableLLMError）。"""
    if resp.is_success:
        return

    detail = ""
    try:
        err_json = resp.json()
        if isinstance(err_json, dict):
            err_obj = err_json.get("error")
            if isinstance(err_obj, dict):
                detail = err_obj.get("message") or ""
            elif isinstance(err_obj, str):
                detail = err_obj
            else:
                detail = err_json.get("message") or ""
    except Exception:
        detail = resp.text[:200]

    code = resp.status_code
    if code == 401:
        raise LLMError(f"【{label}】API Key 无效或已过期（401）：{detail}")
    if code == 402:
        raise LLMError(f"【{label}】账户余额不足或额度已用完（402）：{detail}")
    if code == 404:
        raise LLMError(f"【{label}】接口地址或模型名称不存在（404）：{detail}")
    if code == 429:
        raise _RetryableLLMError(f"【{label}】请求过于频繁或触发限流（429），请稍后再试：{detail}")
    if code in _RETRYABLE_STATUS_CODES:
        raise _RetryableLLMError(f"【{label}】上游服务暂时繁忙（HTTP {code}）：{detail or resp.text[:200]}")
    raise LLMError(f"【{label}】接口返回错误（HTTP {code}）：{detail or resp.text[:200]}")


def extract_json_from_text(text: str) -> Any:
    """
    从大模型回复文本中稳健提取 JSON 对象或 JSON 数组。
    兼容模型在 JSON 外包裹 ```json ... ``` 代码块或附带前后解释文字的情况。
    """
    cleaned = text.strip()

    # 1. 优先尝试直接整体解析
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # 2. 提取 Markdown 代码块里的 JSON 内容
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        inner = fence_match.group(1).strip()
        try:
            return json.loads(inner)
        except json.JSONDecodeError:
            pass

    # 3. 退而求其次：截取最外层 {...} 或 [...] 子串尝试解析
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = cleaned.find(open_ch)
        end = cleaned.rfind(close_ch)
        if start != -1 and end > start:
            candidate = cleaned[start : end + 1]
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue

    raise LLMError("AI 返回结果未能解析为有效 JSON，请重试一次。")
