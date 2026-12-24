"""
ScholarPilot 阶段 3 情报雷达引擎
核心能力：
1. 双引擎网页抓取：极速快眼（httpx）+ 透视加强（D 盘 Scrapling 无头浏览器），auto 模式自动降级补抓 SPA 动态页面。
2. 多模式解析：网页公告列表（list）、单页正文变动（page）、RSS/Atom 订阅（rss）、A 股实时行情（stock）。
3. 两级去重与 AI 降噪：关键词白/黑名单过滤 + 哈希增量对比 + AI 提炼人话摘要与 DDL + 自动送入收集箱与主动推送。
4. AI 一句话智能寻源：根据用户自然语言（如“浙江工商大学官网”“A股茅台股价”“原神重大更新”）自动查标/联网搜索并推荐监控方案。
"""

import asyncio
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any
from urllib.parse import quote, urljoin, urlparse, urlunparse

import httpx
from lxml import etree, html as lxml_html

from app.config import get_scrapling_python_path
from app.database import db_session, now_iso
from app.llm_client import LLMError, call_llm, extract_json_from_text, has_active_profile, select_active_profile
from app.logger import get_logger
from app.search_engine import upsert_search_doc
from app.security import validate_external_url
from app.utils import get_app_settings_map

logger = get_logger("radar_engine")

# 桥接脚本路径（位于同目录下）
BRIDGE_SCRIPT_PATH = Path(__file__).resolve().parent / "scrapling_bridge.py"

# 默认请求头：模拟常规桌面浏览器，避免学校或资讯站直接拦截默认 Python UA
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# 常见 A 股大盘指数快捷映射表（腾讯行情接口前缀）
STOCK_INDEX_ALIASES: dict[str, str] = {
    "上证指数": "sh000001",
    "上证": "sh000001",
    "大盘": "sh000001",
    "深证成指": "sz399001",
    "深成指": "sz399001",
    "创业板指": "sz399006",
    "创业板": "sz399006",
    "沪深300": "sh000300",
    "科创50": "sh000688",
    "中证500": "sh000905",
}

# 匹配日期字符串的正则（用于辅助识别列表项中的公告日期）
_DATE_RE = re.compile(r"20\d{2}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?")

# 默认不硬编码任何具体学校/游戏/个股示例预设，完全交给用户自由订阅或 AI 寻源
RADAR_PRESETS: list[dict[str, Any]] = []


def _resolve_scrapling_exe() -> Path:
    """读取用户设置或环境变量中的透视引擎 Python 路径。"""
    try:
        with db_session() as conn:
            settings = get_app_settings_map(conn)
        return get_scrapling_python_path(settings)
    except Exception:
        return get_scrapling_python_path()


def is_scrapling_available() -> bool:
    """检查 D 盘现成的 Scrapling 虚拟环境与桥接脚本是否就绪。"""
    return _resolve_scrapling_exe().is_file() and BRIDGE_SCRIPT_PATH.is_file()


def normalize_radar_url(url: str, monitor_type: str = "list") -> str:
    """
    将监控目标 URL / 股票代码做统一规范化处理，确保查重不受末尾斜杠、大小写或锚点干扰：
    - 股票类型（stock）：统一小写、去空白并按逗号去重排序；
    - 网页/RSS 类型：统一 scheme 与域名小写，剥离 #fragment，非根路径去掉末尾多余斜杠 /。
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    if monitor_type == "stock":
        parts = sorted({p.strip().lower() for p in re.split(r"[,，\s]+", raw) if p.strip()})
        return ",".join(parts)

    parsed = urlparse(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw.rstrip("/").lower()
    clean_path = parsed.path.rstrip("/")
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), clean_path, parsed.params, parsed.query, ""))


def find_duplicate_radar_source(
    conn: sqlite3.Connection,
    url: str,
    monitor_type: str = "list",
    exclude_id: int | None = None,
) -> dict[str, Any] | None:
    """在 radar_sources 中查找规范化后指向同一目标的已有监控源，命中则返回其字典。"""
    target = normalize_radar_url(url, monitor_type)
    if not target:
        return None
    rows = conn.execute("SELECT id, name, url, monitor_type FROM radar_sources ORDER BY id ASC").fetchall()
    for row in rows:
        if exclude_id is not None and int(row["id"]) == exclude_id:
            continue
        if normalize_radar_url(str(row["url"] or ""), str(row["monitor_type"] or "list")) == target:
            return dict(row)
    return None


def _decode_html_bytes(raw_bytes: bytes, declared_charset: str | None = None) -> str:
    """智能探测网页编码（兼容国内高校网站常见的 UTF-8 / GBK / GB18030）。"""
    # 1. 先尝试头部声明或 HTML meta charset
    head_ascii = raw_bytes[:2048].decode("ascii", errors="ignore")
    meta_match = re.search(r"charset=['\"]?([a-zA-Z0-9_-]+)", head_ascii, re.IGNORECASE)
    candidates = []
    if declared_charset:
        candidates.append(declared_charset)
    if meta_match:
        candidates.append(meta_match.group(1))
    candidates.extend(["utf-8", "gb18030", "gbk"])

    seen: set[str] = set()
    for enc in candidates:
        low = enc.lower().strip()
        if not low or low in seen:
            continue
        seen.add(low)
        try:
            return raw_bytes.decode(low)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw_bytes.decode("utf-8", errors="replace")


async def _fetch_fast(url: str, timeout: float = 18.0) -> str:
    """极速快眼引擎：基于 httpx 直接发起异步 HTTP 请求。"""
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, trust_env=True) as client:
        resp = await client.get(url, headers=DEFAULT_HEADERS)
        if resp.status_code >= 400:
            raise RuntimeError(f"网页返回 HTTP {resp.status_code}")
        return _decode_html_bytes(resp.content, resp.encoding)


async def _fetch_browser(url: str, timeout: int = 40) -> tuple[str, str]:
    """透视加强引擎：通过子进程调用 D 盘 Scrapling 无头浏览器渲染完整页面。"""
    scrapling_exe = _resolve_scrapling_exe()
    if not (scrapling_exe.is_file() and BRIDGE_SCRIPT_PATH.is_file()):
        raise RuntimeError(
            f"未找到 D 盘透视引擎环境：{scrapling_exe}，请改用快眼模式或检查环境。"
        )

    proc = await asyncio.create_subprocess_exec(
        str(scrapling_exe),
        str(BRIDGE_SCRIPT_PATH),
        url,
        "--timeout",
        str(timeout),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=timeout + 15)
    except asyncio.TimeoutError as exc:
        proc.kill()
        raise RuntimeError("透视浏览器抓取超时，请稍后再试。") from exc

    stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    if not stdout_text:
        err_tail = stderr_bytes.decode("utf-8", errors="replace").strip()[-300:]
        raise RuntimeError(f"透视引擎未返回有效数据：{err_tail or '未知错误'}")

    # 取最后一行 JSON（防御底层偶尔输出提示日志）
    last_line = stdout_text.splitlines()[-1].strip()
    try:
        payload = json.loads(last_line)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"透视引擎输出解析失败：{last_line[:160]}") from exc

    if not payload.get("ok"):
        raise RuntimeError(payload.get("error") or "透视引擎抓取失败")

    return str(payload.get("html") or ""), str(payload.get("engine") or "stealthy")


def _visible_text_length(html_text: str) -> int:
    """粗略估算去掉 HTML 标签与脚本后的可见纯文本长度，用于识别 SPA 空壳页。"""
    if not html_text:
        return 0
    try:
        doc = lxml_html.fromstring(html_text)
        for bad in doc.xpath("//script|//style|//noscript"):
            bad.drop_tree()
        text = re.sub(r"\s+", "", doc.text_content() or "")
        return len(text)
    except Exception:
        return len(re.sub(r"<[^>]+>|\s+", "", html_text))


async def fetch_html(url: str, engine: str = "auto") -> tuple[str, str]:
    """
    统一双引擎网页抓取入口：
    - fast：只用 httpx 极速快眼；
    - browser：直接启用 D 盘 Scrapling 透视浏览器；
    - auto：先用快眼试抓，若疑似 JS 动态空壳页面或被轻量拦截，再自动切换透视引擎补抓。
    返回 (html_text, 实际使用的引擎标记)。
    """
    target_url = url.strip()
    if not target_url.startswith(("http://", "https://")):
        target_url = "https://" + target_url
    # 安全校验：禁止雷达请求拐回本机或局域网内网地址（防 SSRF）
    target_url = validate_external_url(target_url)

    if engine == "browser":
        html_text, used = await _fetch_browser(target_url)
        return html_text, used

    if engine == "fast":
        html_text = await _fetch_fast(target_url)
        return html_text, "fast"

    # auto 模式：快眼先行，发现动态空壳或失败时自动升级透视模式
    try:
        html_text = await _fetch_fast(target_url)
        if len(html_text) >= 800 and _visible_text_length(html_text) >= 160:
            return html_text, "fast"
    except Exception as fast_exc:
        if not is_scrapling_available():
            raise fast_exc

    if is_scrapling_available():
        html_text, used = await _fetch_browser(target_url)
        return html_text, f"auto->{used}"

    raise RuntimeError("网页需要动态浏览器渲染，但本机透视引擎不可用。")


def _clean_text(s: str) -> str:
    """将空白字符合并成单个空格并去除首尾空白。"""
    return re.sub(r"\s+", " ", s or "").strip()


def _select_elements(doc: lxml_html.HtmlElement, css_selector: str) -> list[Any]:
    """支持常见简单 CSS 选择器或 XPath 表达式的元素筛选器（不强依赖 cssselect 包）。"""
    sel = (css_selector or "").strip()
    if not sel:
        return []
    if sel.startswith(("/", "./", "(")):
        return doc.xpath(sel)
    # 尝试 lxml.cssselect（若环境恰好安装）
    try:
        return doc.cssselect(sel)
    except Exception:
        pass

    # 内置轻量 CSS 选择器转换：支持 #id、.class、tag.class 及空格后代组合
    parts = [p for p in sel.split() if p]
    xpath_parts: list[str] = []
    for part in parts:
        if part.startswith("#"):
            xpath_parts.append(f"//*[@id='{part[1:]}']")
        elif part.startswith("."):
            cls = part[1:]
            xpath_parts.append(f"//*[contains(concat(' ', normalize-space(@class), ' '), ' {cls} ')]")
        elif "." in part:
            tag, cls = part.split(".", 1)
            xpath_parts.append(f"//{tag}[contains(concat(' ', normalize-space(@class), ' '), ' {cls} ')]")
        elif "#" in part:
            tag, el_id = part.split("#", 1)
            xpath_parts.append(f"//{tag}[@id='{el_id}']")
        else:
            xpath_parts.append(f"//{part}")
    xpath_expr = "".join(xpath_parts)
    if xpath_expr.startswith("//"):
        xpath_expr = "." + xpath_expr
    try:
        return doc.xpath(xpath_expr)
    except Exception:
        return []


def extract_list_items(html_text: str, base_url: str, css_selector: str = "") -> list[dict[str, str]]:
    """
    从官网首页或栏目列表页提取新闻/公告条目清单。
    策略：优先按用户自定义的 CSS/XPath 提取；未填则自动过滤掉菜单导航短链接，保留真实公告标题与日期。
    """
    if not html_text.strip():
        return []
    doc = lxml_html.fromstring(html_text)
    for bad in doc.xpath("//script|//style|//noscript"):
        bad.drop_tree()

    # 若未指定选择器，先剔除明显属于页脚版权或顶栏导航的噪音元素，但保留主体链接
    if css_selector.strip():
        roots = _select_elements(doc, css_selector)
        anchors: list[Any] = []
        for el in roots:
            if getattr(el, "tag", "") == "a":
                anchors.append(el)
            else:
                anchors.extend(el.xpath(".//a[@href]"))
    else:
        anchors = doc.xpath("//a[@href]")

    results: list[dict[str, str]] = []
    seen_keys: set[str] = set()
    noise_titles = {"查看更多", "更多>>", "更多", "详情", "点击查看", "返回顶部", "网站地图", "联系我们", "English"}

    for a in anchors:
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue

        # 优先取 title 属性或可见文字，防止截断标题丢失全称
        visible_text = _clean_text(a.text_content())
        attr_title = _clean_text(a.get("title") or "")
        title = attr_title if len(attr_title) > len(visible_text) else visible_text
        if not title or title in noise_titles:
            continue

        # 从父级 li/tr/div 尝试提取同行发布日期
        parent_text = ""
        parent = a.getparent()
        if parent is not None:
            parent_text = _clean_text(parent.text_content())
        date_match = _DATE_RE.search(parent_text) or _DATE_RE.search(title)
        published_at = date_match.group(0) if date_match else ""

        # 未填选择器时，通过字数与日期特征过滤纯菜单短词（如“学院概况”“首页”）
        if not css_selector.strip():
            if len(title) < 8 and not published_at:
                continue

        full_url = urljoin(base_url, href)
        # 若标题本身过长，裁剪到合理范围
        clean_title = title[:160]
        dedup_hash = hashlib.sha256(f"{full_url}|{clean_title}".encode("utf-8")).hexdigest()[:24]
        if dedup_hash in seen_keys:
            continue
        seen_keys.add(dedup_hash)

        results.append(
            {
                "item_key": dedup_hash,
                "title": clean_title,
                "item_url": full_url,
                "published_at": published_at,
                "raw_snippet": parent_text[:280] if parent_text and parent_text != clean_title else clean_title,
            }
        )
        if len(results) >= 30:
            break

    return results


def extract_rss_items(xml_text: str, base_url: str) -> list[dict[str, str]]:
    """解析标准 RSS 2.0 或 Atom XML 订阅源。"""
    if not xml_text.strip():
        return []
    parser = etree.XMLParser(recover=True, resolve_entities=False)
    root = etree.fromstring(xml_text.encode("utf-8", errors="replace"), parser=parser)
    if root is None:
        return []

    items: list[dict[str, str]] = []
    # 兼容 RSS <item> 与 Atom <entry>
    nodes = root.xpath("//item") or root.xpath("//*[local-name()='entry']")
    for node in nodes[:30]:
        title = _clean_text("".join(node.xpath("./*[local-name()='title']//text()")))
        link_els = node.xpath("./*[local-name()='link']")
        link = ""
        if link_els:
            link = _clean_text(link_els[0].get("href") or "".join(link_els[0].itertext()))
        if not link:
            link = _clean_text("".join(node.xpath("./*[local-name()='guid']//text()")))
        full_url = urljoin(base_url, link) if link else base_url

        pub = _clean_text(
            "".join(
                node.xpath(
                    "./*[local-name()='pubDate' or local-name()='updated' or local-name()='published']//text()"
                )
            )
        )
        desc_raw = "".join(
            node.xpath("./*[local-name()='description' or local-name()='summary' or local-name()='content']//text()")
        )
        desc_plain = _clean_text(re.sub(r"<[^>]+>", " ", desc_raw))
        if not title:
            continue
        item_key = hashlib.sha256(f"{full_url}|{title}".encode("utf-8")).hexdigest()[:24]
        items.append(
            {
                "item_key": item_key,
                "title": title[:160],
                "item_url": full_url,
                "published_at": pub[:40],
                "raw_snippet": desc_plain[:400] or title,
            }
        )
    return items


def extract_clean_article(html_text: str, base_url: str) -> dict[str, str]:
    """清洗网页中的导航/脚部/脚本噪音，提取标题、正文文本与内容指纹（用于单页监控与网址吞咽）。"""
    if not html_text.strip():
        return {"title": base_url, "text": "", "content_hash": ""}

    doc = lxml_html.fromstring(html_text)
    title_nodes = doc.xpath("//title/text()")
    page_title = _clean_text(title_nodes[0]) if title_nodes else ""

    # 剥离常见噪音标签
    for bad in doc.xpath("//script|//style|//noscript|//svg|//iframe"):
        bad.drop_tree()

    # 优先寻找正文语义容器
    main_nodes = doc.xpath("//article | //main | //*[@id='content' or @id='main' or contains(@class,'article') or contains(@class,'content')]")
    target_node = main_nodes[0] if main_nodes else doc
    if target_node is doc:
        for chrome in doc.xpath("//header|//footer|//nav"):
            chrome.drop_tree()

    lines = [_clean_text(line) for line in (target_node.text_content() or "").splitlines()]
    compact_lines = [line for line in lines if len(line) >= 2]
    body_text = "\n".join(compact_lines)[:12000]
    if not page_title and compact_lines:
        page_title = compact_lines[0][:80]

    content_hash = hashlib.sha256(body_text.encode("utf-8")).hexdigest()
    return {
        "title": (page_title or base_url)[:140],
        "text": body_text,
        "content_hash": content_hash,
    }


async def _resolve_stock_code(client: httpx.AsyncClient, token: str) -> str | None:
    """将用户输入的代码或中文股票名解析为腾讯行情标准代码（如 sh600519）。"""
    raw = token.strip()
    if not raw:
        return None
    if raw in STOCK_INDEX_ALIASES:
        return STOCK_INDEX_ALIASES[raw]

    low = raw.lower()
    if re.fullmatch(r"(sh|sz|bj)\d{6}", low):
        return low
    if re.fullmatch(r"\d{6}", low):
        if low.startswith(("6", "9")):
            return f"sh{low}"
        if low.startswith(("4", "8")):
            return f"bj{low}"
        return f"sz{low}"

    # 中文名称通过腾讯智能提示接口检索真实代码
    search_url = f"https://smartbox.gtimg.cn/s3/?v=2&q={quote(raw)}&t=gp"
    try:
        resp = await client.get(search_url, timeout=8.0)
        text = resp.text
        # 响应形如：v_hint="sh~600519~\u8d35\u5dde\u8305\u53f0~gzmt~GP-A^..."
        match = re.search(r'v_hint="([^"]+)"', text)
        if not match:
            return None
        first_entry = match.group(1).split("^")[0]
        parts = first_entry.split("~")
        if len(parts) >= 2 and parts[0] in ("sh", "sz", "bj") and re.fullmatch(r"\d{6}", parts[1]):
            return f"{parts[0]}{parts[1]}"
    except Exception:
        return None
    return None


async def fetch_stock_quotes(raw_query: str) -> list[dict[str, Any]]:
    """
    获取 A 股实时行情报价（支持传入“上证指数, 贵州茅台”或“sh000001,600519”）。
    数据来自公开腾讯行情接口，零第三方金融包依赖。
    """
    tokens = [t.strip() for t in re.split(r"[,，、\s;；]+", raw_query or "") if t.strip()][:8]
    if not tokens:
        return []

    async with httpx.AsyncClient(timeout=10.0, trust_env=True) as client:
        resolved_codes: list[str] = []
        for tk in tokens:
            code = await _resolve_stock_code(client, tk)
            if code and code not in resolved_codes:
                resolved_codes.append(code)

        if not resolved_codes:
            return []

        resp = await client.get(f"https://qt.gtimg.cn/q={','.join(resolved_codes)}")
        # 腾讯行情正文采用 GBK 编码
        body = resp.content.decode("gbk", errors="replace")

    quotes: list[dict[str, Any]] = []
    for line in body.splitlines():
        m = re.match(r'^v_([a-z]{2}\d{6})="([^"]+)"', line.strip())
        if not m:
            continue
        full_code = m.group(1)
        fields = m.group(2).split("~")
        if len(fields) < 35:
            continue
        try:
            price = float(fields[3] or 0)
            prev_close = float(fields[4] or 0)
            change_val = float(fields[31] or 0)
            change_pct = float(fields[32] or 0)
            high_val = float(fields[33] or 0)
            low_val = float(fields[34] or 0)
        except ValueError:
            continue

        quotes.append(
            {
                "full_code": full_code,
                "code": fields[2],
                "name": fields[1],
                "price": price,
                "prev_close": prev_close,
                "change": change_val,
                "change_pct": change_pct,
                "high": high_val,
                "low": low_val,
                "quote_time": fields[30] if len(fields) > 30 else "",
            }
        )
    return quotes


def _match_keywords(text: str, include_csv: str, exclude_csv: str) -> bool:
    """两级关键词过滤：先排除黑名单，再检查是否命中关注白名单（白名单留空代表全放行）。"""
    haystack = (text or "").lower()
    excludes = [k.strip().lower() for k in re.split(r"[,，;；]+", exclude_csv or "") if k.strip()]
    for ex in excludes:
        if ex in haystack:
            return False

    includes = [k.strip().lower() for k in re.split(r"[,，;；]+", include_csv or "") if k.strip()]
    if not includes:
        return True
    return any(inc in haystack for inc in includes)


def calc_next_check_at(
    schedule_type: str,
    interval_minutes: int,
    daily_times_json: str,
    now_dt: datetime | None = None,
) -> str:
    """根据用户自主设置的巡检周期计算下一次检查时间（YYYY-MM-DD HH:MM:SS）。"""
    ref = now_dt or datetime.now()
    if schedule_type == "daily_times":
        try:
            raw_list = json.loads(daily_times_json or "[]")
        except json.JSONDecodeError:
            raw_list = []
        valid_times: list[tuple[int, int]] = []
        for item in raw_list:
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(item).strip())
            if m:
                hh, mm = int(m.group(1)), int(m.group(2))
                if 0 <= hh <= 23 and 0 <= mm <= 59:
                    valid_times.append((hh, mm))
        valid_times = sorted(set(valid_times))
        if valid_times:
            # 寻找今天还没到的时间点；如果今天全过了，取明天第一个时间点
            for hh, mm in valid_times:
                cand = ref.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if cand > ref + timedelta(seconds=15):
                    return cand.strftime("%Y-%m-%d %H:%M:%S")
            hh, mm = valid_times[0]
            tomorrow = (ref + timedelta(days=1)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            return tomorrow.strftime("%Y-%m-%d %H:%M:%S")

    safe_minutes = max(5, min(10080, int(interval_minutes or 60)))
    return (ref + timedelta(minutes=safe_minutes)).strftime("%Y-%m-%d %H:%M:%S")


async def _summarize_radar_item(
    profile: dict[str, Any] | None,
    source_name: str,
    title: str,
    snippet: str,
) -> tuple[str, int]:
    """用大模型把一条新抓到的公告压缩成人话摘要并评估相关度（未配 Key 时直接返回原文片段）。"""
    if not profile:
        return snippet[:180], 80
    try:
        prompt = (
            f"监控源：{source_name}\n"
            f"标题：{title}\n"
            f"片段：{snippet[:600]}\n\n"
            "请返回 JSON：{\"summary\": \"一句40字以内的大白话核心摘要\", \"relevance\": 0到100的整数}"
        )
        raw = await call_llm(
            profile,
            system_prompt="你是高校信息筛选助手，只输出合法 JSON。",
            user_prompt=prompt,
            temperature=0.2,
            scene="radar_filter",
        )
        parsed = extract_json_from_text(raw)
        if isinstance(parsed, dict):
            summary = str(parsed.get("summary") or snippet)[:220]
            rel = int(parsed.get("relevance") or 80)
            return summary, max(0, min(100, rel))
    except Exception as exc:
        logger.warning("雷达 AI 摘要提炼失败（已降级用原文片段）：%s", exc)
    return snippet[:180], 80


async def preview_radar_target(
    url: str,
    monitor_type: str = "list",
    fetch_engine: str = "auto",
    css_selector: str = "",
) -> dict[str, Any]:
    """添加监控源前实时试抓一次，让用户直观验证能不能抓到内容。"""
    if monitor_type == "stock":
        quotes = await fetch_stock_quotes(url)
        if not quotes:
            raise RuntimeError("未找到对应的 A 股标的行情，请试试输入股票代码（如 600519）或简称（如 贵州茅台、上证指数）。")
        items = [
            {
                "title": f"{q['name']}（{q['full_code']}）现价 {q['price']:.2f}（{q['change_pct']:+.2f}%）",
                "item_url": f"https://gu.qq.com/{q['full_code']}",
                "published_at": q["quote_time"],
                "raw_snippet": f"今开/昨收 {q['prev_close']:.2f} | 最高 {q['high']:.2f} | 最低 {q['low']:.2f}",
            }
            for q in quotes
        ]
        return {"engine_used": "stock_api", "count": len(items), "items": items, "quotes": quotes}

    raw_text, used_engine = await fetch_html(url, engine=fetch_engine)
    if monitor_type == "rss":
        items = extract_rss_items(raw_text, url)
    elif monitor_type == "page":
        article = extract_clean_article(raw_text, url)
        items = [
            {
                "title": article["title"],
                "item_url": url,
                "published_at": now_iso()[:10],
                "raw_snippet": article["text"][:320],
            }
        ]
    else:
        items = extract_list_items(raw_text, url, css_selector=css_selector)

    return {"engine_used": used_engine, "count": len(items), "items": items[:12]}


async def run_radar_check(source_id: int, manual: bool = False) -> dict[str, Any]:
    """
    执行单个雷达监控源的完整巡检流程：
    抓数据 -> 关键词/哈希过滤 -> 增量入库 -> AI 提炼 -> 自动入收集箱 -> 主动推送提醒。
    """
    from app.notifier import dispatch_notification

    with db_session() as conn:
        row = conn.execute("SELECT * FROM radar_sources WHERE id = ?", (source_id,)).fetchone()
        if not row:
            raise RuntimeError("监控源不存在")
        source = dict(row)

    is_first_baseline = not bool((source.get("last_checked_at") or "").strip())
    ts = now_iso()
    new_items_created: list[dict[str, Any]] = []

    try:
        mtype = source["monitor_type"]
        # 分支 1：A 股实时行情巡检
        if mtype == "stock":
            quotes = await fetch_stock_quotes(source["url"])
            if not quotes:
                raise RuntimeError("未能获取到任何股票行情数据")
            hour_slot = datetime.now().strftime("%Y%m%d_%H%M" if manual else "%Y%m%d_%H")
            summary_lines = [
                f"{q['name']}({q['code']}): {q['price']:.2f} ({q['change_pct']:+.2f}%)"
                for q in quotes
            ]
            max_abs_pct = max(abs(float(q["change_pct"])) for q in quotes)
            alert_pct = float(source.get("stock_alert_pct") or 0.0)
            should_alert = (alert_pct <= 0 and not manual) or (alert_pct > 0 and max_abs_pct >= alert_pct)

            title = f"📈 {source['name']} 行情播报（{datetime.now().strftime('%H:%M')}）"
            body_text = " | ".join(summary_lines)
            item_key = f"stock_{hour_slot}_{hashlib.md5(body_text.encode('utf-8')).hexdigest()[:8]}"

            with db_session() as conn:
                cur_ri = conn.execute(
                    """
                    INSERT OR IGNORE INTO radar_items (
                        source_id, item_key, title, item_url, summary, ai_relevance,
                        raw_snippet, published_at, pushed, is_read, created_at
                    ) VALUES (?, ?, ?, ?, ?, 90, ?, ?, 0, 0, ?)
                    """,
                    (
                        source_id,
                        item_key,
                        title,
                        f"https://gu.qq.com/{quotes[0]['full_code']}",
                        body_text,
                        "\n".join(summary_lines),
                        ts,
                        ts,
                    ),
                )
                if cur_ri.rowcount > 0 and cur_ri.lastrowid:
                    upsert_search_doc(conn, "radar", int(cur_ri.lastrowid), title, body_text, meta=source["name"])
                next_at = calc_next_check_at(
                    source["schedule_type"], source["interval_minutes"], source["daily_times_json"]
                )
                conn.execute(
                    """
                    UPDATE radar_sources SET
                        last_checked_at = ?, next_check_at = ?, last_status = 'ok',
                        last_error = '', last_item_count = ?, consecutive_failures = 0, updated_at = ?
                    WHERE id = ?
                    """,
                    (ts, next_at, len(quotes), ts, source_id),
                )

            if should_alert and source.get("auto_push"):
                await dispatch_notification(
                    scene="radar",
                    title=title,
                    content="\n".join(summary_lines),
                    dedup_key=f"radar_stock_{source_id}_{hour_slot}",
                    link_url=f"https://gu.qq.com/{quotes[0]['full_code']}",
                )
            return {"ok": True, "new_count": 1, "total_fetched": len(quotes), "baseline": False}

        # 分支 2：网页抓取（list / page / rss）
        raw_html, _used_engine = await fetch_html(source["url"], engine=source["fetch_engine"])

        if mtype == "page":
            article = extract_clean_article(raw_html, source["url"])
            new_hash = article["content_hash"]
            old_hash = source.get("last_hash") or ""
            changed = bool(new_hash and new_hash != old_hash)
            items_to_process: list[dict[str, str]] = []
            if changed:
                items_to_process = [
                    {
                        "item_key": f"page_{new_hash[:20]}",
                        "title": f"页面更新：{article['title']}",
                        "item_url": source["url"],
                        "published_at": ts[:10],
                        "raw_snippet": article["text"][:450],
                    }
                ]
        elif mtype == "rss":
            items_to_process = extract_rss_items(raw_html, source["url"])
            new_hash = source.get("last_hash") or ""
        else:
            items_to_process = extract_list_items(raw_html, source["url"], css_selector=source.get("css_selector") or "")
            new_hash = source.get("last_hash") or ""

        # 关键词两级过滤
        filtered_items = [
            it
            for it in items_to_process
            if _match_keywords(
                f"{it['title']} {it.get('raw_snippet', '')}",
                source.get("keywords_include") or "",
                source.get("keywords_exclude") or "",
            )
        ]

        # 首次建立基线最多存前 8 条历史（标记已推送位=0且不发群轰炸），后续只抓新增
        candidates = filtered_items[:8] if is_first_baseline else filtered_items

        with db_session() as conn:
            existing_rows = conn.execute(
                "SELECT item_key FROM radar_items WHERE source_id = ?", (source_id,)
            ).fetchall()
            existing_keys = {r["item_key"] for r in existing_rows}

        fresh_items = [it for it in candidates if it["item_key"] not in existing_keys]
        ai_profile: dict[str, Any] | None = None
        if fresh_items and not is_first_baseline and source.get("use_ai_filter"):
            with db_session() as conn:
                if has_active_profile(conn):
                    ai_profile = select_active_profile(conn, preferred_role="fast", require_vision=False)

        for it in fresh_items:
            summary_text = it.get("raw_snippet") or it["title"]
            relevance = 85
            if ai_profile is not None:
                summary_text, relevance = await _summarize_radar_item(
                    ai_profile, source["name"], it["title"], summary_text
                )

            inbox_id = None
            if not is_first_baseline and source.get("auto_to_inbox"):
                with db_session() as conn:
                    raw_inbox_body = f"【情报雷达自动捕获 · {source['name']}】\n原文链接：{it['item_url']}\n\n{it.get('raw_snippet', '')}"
                    cur = conn.execute(
                        """
                        INSERT INTO inbox_items (
                            title, raw_content, source_type, ai_status, ai_summary,
                            ai_category, tags_json, created_at, updated_at
                        ) VALUES (?, ?, 'radar', 'done', ?, '日程通知', ?, ?, ?)
                        """,
                        (
                            it["title"][:140],
                            raw_inbox_body,
                            summary_text,
                            json.dumps(["情报雷达", source["name"]], ensure_ascii=False),
                            ts,
                            ts,
                        ),
                    )
                    inbox_id = cur.lastrowid
                    upsert_search_doc(
                        conn,
                        "inbox",
                        int(inbox_id),
                        it["title"][:140],
                        f"{summary_text}\n{raw_inbox_body}",
                        meta="日程通知",
                    )

            with db_session() as conn:
                cur_r = conn.execute(
                    """
                    INSERT OR IGNORE INTO radar_items (
                        source_id, item_key, title, item_url, summary, ai_relevance,
                        raw_snippet, published_at, pushed, inbox_item_id, is_read, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, ?)
                    """,
                    (
                        source_id,
                        it["item_key"],
                        it["title"][:160],
                        it["item_url"],
                        summary_text,
                        relevance,
                        it.get("raw_snippet", "")[:500],
                        it.get("published_at", ""),
                        inbox_id,
                        ts,
                    ),
                )
                if cur_r.rowcount > 0 and cur_r.lastrowid:
                    upsert_search_doc(
                        conn,
                        "radar",
                        int(cur_r.lastrowid),
                        it["title"][:160],
                        f"{summary_text}\n{it.get('raw_snippet', '')}",
                        meta=source["name"],
                    )
            new_items_created.append({**it, "summary": summary_text, "relevance": relevance})

        # 非首次基线且有高相关新增时触发主动推送（合并成一条避免单轮连发轰炸）
        if new_items_created and not is_first_baseline and source.get("auto_push"):
            high_items = [x for x in new_items_created if int(x.get("relevance", 80)) >= 45] or new_items_created
            lines = []
            for idx, hit in enumerate(high_items[:5], 1):
                lines.append(f"{idx}. {hit['title']}\n   摘要：{hit['summary']}\n   链接：{hit['item_url']}")
            push_title = f"🛰️ 情报雷达命中：{source['name']}（{len(high_items)} 条新动态）"
            push_res = await dispatch_notification(
                scene="radar",
                title=push_title,
                content="\n".join(lines),
                dedup_key=f"radar_{source_id}_{high_items[0]['item_key']}",
                link_url=high_items[0]["item_url"],
            )
            if push_res.get("sent_count", 0) > 0:
                with db_session() as conn:
                    for hit in high_items:
                        conn.execute(
                            "UPDATE radar_items SET pushed = 1 WHERE source_id = ? AND item_key = ?",
                            (source_id, hit["item_key"]),
                        )

        with db_session() as conn:
            next_at = calc_next_check_at(
                source["schedule_type"], source["interval_minutes"], source["daily_times_json"]
            )
            conn.execute(
                """
                UPDATE radar_sources SET
                    last_checked_at = ?, next_check_at = ?, last_status = 'ok',
                    last_error = '', last_hash = ?, last_item_count = ?,
                    consecutive_failures = 0, updated_at = ?
                WHERE id = ?
                """,
                (ts, next_at, new_hash, len(filtered_items), ts, source_id),
            )

        return {
            "ok": True,
            "new_count": len(new_items_created),
            "total_fetched": len(filtered_items),
            "baseline": is_first_baseline,
        }

    except Exception as exc:
        err_msg = str(exc)[:300]
        with db_session() as conn:
            fails = int(source.get("consecutive_failures") or 0) + 1
            # 连续失败时做轻量退避，至少 15 分钟后再试
            backoff_minutes = min(360, max(15, int(source.get("interval_minutes") or 60) * min(fails, 4)))
            next_at = calc_next_check_at("interval", backoff_minutes, "[]")
            conn.execute(
                """
                UPDATE radar_sources SET
                    last_checked_at = ?, next_check_at = ?, last_status = 'error',
                    last_error = ?, consecutive_failures = ?, updated_at = ?
                WHERE id = ?
                """,
                (ts, next_at, err_msg, fails, ts, source_id),
            )
        return {"ok": False, "error": err_msg, "new_count": 0}


async def _search_public_web(query: str) -> list[dict[str, str]]:
    """通过公开搜索引擎网页提取真实候选网址与标题（Bing CN 与 DuckDuckGo 互为兜底）。"""
    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True, trust_env=True) as client:
        # 1. 尝试 Bing 中文搜索
        try:
            resp = await client.get(
                f"https://cn.bing.com/search?q={quote(query)}",
                headers=DEFAULT_HEADERS,
            )
            if resp.status_code == 200:
                doc = lxml_html.fromstring(resp.text)
                for li in doc.xpath("//li[contains(@class,'b_algo')]")[:8]:
                    a_els = li.xpath(".//h2//a[@href]")
                    if not a_els:
                        continue
                    href = (a_els[0].get("href") or "").strip()
                    title = _clean_text(a_els[0].text_content())
                    snippet = _clean_text("".join(li.xpath(".//p//text()")))
                    if href.startswith("http") and href not in seen_urls and title:
                        seen_urls.add(href)
                        results.append({"title": title, "url": href, "snippet": snippet[:200]})
        except Exception as exc:
            logger.warning("AI 智能寻源二次筛选失败（已回退直出搜索候选）：%s", exc)

        # 2. 若 Bing 未返回结果，兜底尝试 DuckDuckGo HTML 版
        if not results:
            try:
                resp = await client.get(
                    f"https://html.duckduckgo.com/html/?q={quote(query)}",
                    headers=DEFAULT_HEADERS,
                )
                if resp.status_code == 200:
                    doc = lxml_html.fromstring(resp.text)
                    for item in doc.xpath("//div[contains(@class,'result')]")[:8]:
                        a_els = item.xpath(".//a[contains(@class,'result__a')]")
                        if not a_els:
                            continue
                        href = (a_els[0].get("href") or "").strip()
                        title = _clean_text(a_els[0].text_content())
                        snippet = _clean_text("".join(item.xpath(".//*[contains(@class,'result__snippet')]//text()")))
                        if href.startswith("http") and href not in seen_urls and title:
                            seen_urls.add(href)
                            results.append({"title": title, "url": href, "snippet": snippet[:200]})
            except Exception:
                pass

    return results


async def discover_sources_with_ai(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    """
    AI 一句话智能寻源：
    - 若识别出股票/大盘/股价意图，直接调用腾讯行情校验出精确代码并推荐 stock 监控方案；
    - 否则通过实时公网搜索抓取候选链接，再让大模型挑出最适合盯梢的 1~3 个官方入口并给出周期建议。
    """
    q = (query or "").strip()
    if not q:
        raise RuntimeError("请输入你想盯的信息主题、网址关键词或股票名称/代码。")

    suggestions: list[dict[str, Any]] = []
    stock_keywords = ("股价", "股票", "a股", "股市", "大盘", "指数", "行情", "涨跌", "上证", "深证", "创业板", "沪深")

    # 1. 优先判定股票行情需求
    if any(kw in q.lower() for kw in stock_keywords):
        cleaned_stock_q = re.sub(r"(今日|今天|实时|最新|查询|查看|盯一下|帮我盯|监控|a股|股价|股票|行情|走势|的)", " ", q, flags=re.IGNORECASE)
        quotes = await fetch_stock_quotes(cleaned_stock_q or "上证指数")
        if quotes:
            names = "、".join(f"{it['name']}({it['price']:.2f}, {it['change_pct']:+.2f}%)" for it in quotes)
            codes = ",".join(it["full_code"] for it in quotes)
            suggestions.append(
                {
                    "name": f"A股行情：{'/'.join(it['name'] for it in quotes)}",
                    "url": codes,
                    "monitor_type": "stock",
                    "fetch_engine": "fast",
                    "interval_minutes": 30,
                    "stock_alert_pct": 1.5,
                    "keywords_include": "",
                    "reason": f"已直连实时行情：{names}，支持按涨跌幅阈值自动提醒。",
                }
            )

    # 2. 联网搜索公开候选地址
    web_hits = await _search_public_web(q)

    # 3. 如果配置了大模型且存在网页候选，请 AI 挑选最权威的 1~3 个监控方案
    if has_active_profile(conn) and web_hits:
        try:
            profile = select_active_profile(conn, preferred_role="fast", require_vision=False)
            prompt = f"""用户想自动盯梢追踪的信息需求是：「{q}」

下面是联网搜到的候选网页：
{json.dumps(web_hits, ensure_ascii=False)}

请从中挑选或整理 1 到 3 个最合适长期自动监控的官网/公告入口，只输出 JSON 数组，每项字段如下：
{{
  "name": "简短好懂的监控名称",
  "url": "完整 URL（如 https://...）",
  "monitor_type": "list | page | rss",
  "fetch_engine": "fast | browser | auto",
  "interval_minutes": 60,
  "keywords_include": "建议关注的逗号分隔关键词，可为空",
  "reason": "一句大白话说明为什么选这个网址"
}}
注意：只能使用上面真实出现的 URL，禁止编造不存在的域名！"""
            raw = await call_llm(
                profile,
                system_prompt="你是 ScholarPilot 智能寻源助手，严格输出合法 JSON 数组。",
                user_prompt=prompt,
                temperature=0.2,
            )
            parsed = extract_json_from_text(raw)
            if isinstance(parsed, list):
                for item in parsed[:3]:
                    if isinstance(item, dict) and str(item.get("url", "")).startswith("http"):
                        suggestions.append(
                            {
                                "name": str(item.get("name") or q)[:60],
                                "url": str(item.get("url")).strip(),
                                "monitor_type": item.get("monitor_type") if item.get("monitor_type") in ("list", "page", "rss") else "list",
                                "fetch_engine": item.get("fetch_engine") if item.get("fetch_engine") in ("auto", "fast", "browser") else "auto",
                                "interval_minutes": max(5, int(item.get("interval_minutes") or 60)),
                                "stock_alert_pct": 0.0,
                                "keywords_include": str(item.get("keywords_include") or ""),
                                "reason": str(item.get("reason") or "AI 根据实时检索结果推荐的权威页面"),
                            }
                        )
        except Exception as exc:
            logger.warning("AI 智能寻源二次筛选失败（已回退直出搜索候选）：%s", exc)

    # 4. 兜底：若未配大模型或 AI 未产出生效项，直接把搜索前 3 条包装成建议卡片
    if len(suggestions) < 2:
        existing_urls = {s["url"] for s in suggestions}
        for w in web_hits[:3]:
            if w["url"] not in existing_urls:
                suggestions.append(
                    {
                        "name": w["title"][:40],
                        "url": w["url"],
                        "monitor_type": "list",
                        "fetch_engine": "auto",
                        "interval_minutes": 120,
                        "stock_alert_pct": 0.0,
                        "keywords_include": "",
                        "reason": w["snippet"] or "来自实时公网搜索的候选网页",
                    }
                )
                existing_urls.add(w["url"])

    return {
        "query": q,
        "suggestions": suggestions[:4],
        "raw_web_hits": web_hits[:6],
    }
