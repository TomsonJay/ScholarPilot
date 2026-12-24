"""
ScholarPilot 阶段 4：乐高自定义 API 技能运行器
职责：
1. 让用户零代码配置外部 HTTP API 技能（如查天气、查百科、发 Webhook）；
2. 内置常见城市中文经纬度速查 + Open-Meteo 实时天气格式化器，开箱即用；
3. 在运行后把状态/耗时写回 custom_api_skills 表，并把结果喂给 AI 助手或前端试运行面板。
"""

import json
import sqlite3
import time
from typing import Any
from urllib.parse import quote

import httpx

from app.database import now_iso
from app.security import validate_external_url

# 常用城市坐标速查表（直接命中免去一次地理编码请求，更快更稳）
_CN_CITY_COORDS: dict[str, tuple[float, float, str]] = {
    "杭州": (30.2741, 120.1551, "浙江杭州"),
    "北京": (39.9042, 116.4074, "北京"),
    "上海": (31.2304, 121.4737, "上海"),
    "广州": (23.1291, 113.2644, "广东广州"),
    "深圳": (22.5431, 114.0579, "广东深圳"),
    "成都": (30.5728, 104.0668, "四川成都"),
    "南京": (32.0603, 118.7969, "江苏南京"),
    "武汉": (30.5928, 114.3055, "湖北武汉"),
    "西安": (34.3416, 108.9398, "陕西西安"),
    "重庆": (29.5630, 106.5516, "重庆"),
    "天津": (39.3434, 117.3616, "天津"),
    "苏州": (31.2989, 120.5853, "江苏苏州"),
    "长沙": (28.2282, 112.9388, "湖南长沙"),
    "厦门": (24.4798, 118.0894, "福建厦门"),
    "宁波": (29.8683, 121.5440, "浙江宁波"),
    "合肥": (31.8206, 117.2272, "安徽合肥"),
}

# WMO 天气代码对照表（把数字代码翻译成大白话）
_WMO_WEATHER_MAP: dict[int, str] = {
    0: "晴朗 ☀️",
    1: "大部晴朗 🌤️",
    2: "多云 ⛅",
    3: "阴天 ☁️",
    45: "有雾 🌫️",
    48: "雾凇 🌫️",
    51: "毛毛细雨 🌦️",
    53: "小雨 🌧️",
    55: "中细雨 🌧️",
    61: "小雨 🌧️",
    63: "中雨 🌧️",
    65: "大雨 ⛈️",
    71: "小雪 ❄️",
    73: "中雪 ❄️",
    75: "大雪 ❄️",
    80: "阵雨 🌦️",
    81: "强阵雨 🌧️",
    95: "雷阵雨 ⛈️",
}


def _update_skill_status(conn: sqlite3.Connection, skill_id: int, ok: bool, error: str = "") -> None:
    """记录某个技能最近一次调用的时间、成功与否和错误信息。"""
    conn.execute(
        """
        UPDATE custom_api_skills
        SET last_called_at = ?, last_status = ?, last_error = ?, updated_at = ?
        WHERE id = ?
        """,
        (now_iso(), "ok" if ok else "error", error[:300], now_iso(), skill_id),
    )


def _fill_template(template: str, params: dict[str, Any], url_encode: bool) -> str:
    """用参数字典安全替换模板中的 {key} 占位符。"""
    result = template or ""
    for k, v in params.items():
        val_str = str(v if v is not None else "")
        if url_encode:
            val_str = quote(val_str, safe="")
        else:
            # 替换进 JSON 字符串体时转义双引号和换行，防止破坏 JSON 语法
            val_str = val_str.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        result = result.replace("{" + str(k) + "}", val_str)
    return result


async def _run_weather_preset(city_raw: str) -> tuple[str, str, int]:
    """
    内置免费 Open-Meteo 实时天气与明日预报查询器：
    先解析城市经纬度，再拉取当前温度与今明两天降水概率。
    """
    city = (city_raw or "杭州").strip().rstrip("市")
    lat = lon = None
    label = city

    if city in _CN_CITY_COORDS:
        lat, lon, label = _CN_CITY_COORDS[city]

    async with httpx.AsyncClient(timeout=15.0, trust_env=True, follow_redirects=True) as client:
        if lat is None or lon is None:
            geo_resp = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": city, "count": 1, "language": "zh"},
            )
            geo_resp.raise_for_status()
            geo_data = geo_resp.json()
            results = geo_data.get("results") or []
            if not results:
                raise ValueError(f"没找到城市「{city}」的坐标，可以换成常见地级市名称再试。")
            lat = float(results[0]["latitude"])
            lon = float(results[0]["longitude"])
            label = f"{results[0].get('admin1', '')}{results[0].get('name', city)}".strip()

        w_resp = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "Asia/Shanghai",
                "forecast_days": 2,
            },
        )
        w_resp.raise_for_status()
        data = w_resp.json()

    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    w_code = int(cur.get("weather_code") or 0)
    w_desc = _WMO_WEATHER_MAP.get(w_code, f"天气代码 {w_code}")
    temp_now = cur.get("temperature_2m", "?")
    humidity = cur.get("relative_humidity_2m", "?")
    wind = cur.get("wind_speed_10m", "?")

    max_list = daily.get("temperature_2m_max") or []
    min_list = daily.get("temperature_2m_min") or []
    rain_list = daily.get("precipitation_probability_max") or []

    today_rain = rain_list[0] if len(rain_list) > 0 else 0
    tomorrow_line = ""
    if len(max_list) > 1 and len(min_list) > 1:
        tmr_rain = rain_list[1] if len(rain_list) > 1 else 0
        umbrella = "记得带伞！" if int(tmr_rain or 0) >= 40 else "大概率不用带伞~"
        tomorrow_line = f"\n• 明天预报：{min_list[1]}~{max_list[1]}°C，最高降水概率 {tmr_rain}%（{umbrella}）"

    summary = (
        f"🌤️ {label}实时天气：{w_desc}，当前 {temp_now}°C（湿度 {humidity}%，风速 {wind} km/h），今日最高降水概率 {today_rain}%。"
        f"{tomorrow_line}"
    )
    return summary, json.dumps(data, ensure_ascii=False)[:1500], w_resp.status_code


async def execute_api_skill(
    conn: sqlite3.Connection,
    skill_row: dict[str, Any],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    统一执行一条乐高 API 技能，并返回友好摘要、状态码、耗时与原始片段。
    """
    skill_id = int(skill_row["id"])
    skill_key = str(skill_row.get("skill_key") or "")
    params_dict = dict(params or {})

    # 1. 如果某些参数未传，自动用 schema 里的 default 值兜底
    try:
        schema = json.loads(skill_row.get("params_schema_json") or "[]")
    except json.JSONDecodeError:
        schema = []
    if isinstance(schema, list):
        for field in schema:
            if isinstance(field, dict):
                fname = str(field.get("name") or "").strip()
                if fname and not str(params_dict.get(fname) or "").strip():
                    params_dict[fname] = str(field.get("default") or "")

    start_ts = time.perf_counter()
    # 发起外网 HTTP 请求前先提交事务，避免占用数据库写锁
    conn.commit()
    try:
        # 2. 对内置天气技能走专门的经纬度解析 + Open-Meteo 友好格式化
        if skill_key == "weather_open_meteo":
            city_val = str(params_dict.get("city") or "杭州")
            summary, raw_preview, status_code = await _run_weather_preset(city_val)
            latency_ms = int((time.perf_counter() - start_ts) * 1000)
            _update_skill_status(conn, skill_id, ok=True)
            return {
                "ok": True,
                "status_code": status_code,
                "latency_ms": latency_ms,
                "summary": summary,
                "raw_preview": raw_preview,
                "error": "",
            }

        # 3. 通用 HTTP 请求分支：强制校验协议与防 SSRF 内网地址拦截
        url = _fill_template(str(skill_row.get("url_template") or ""), params_dict, url_encode=True).strip()
        url = validate_external_url(url)

        method = str(skill_row.get("method") or "GET").upper()
        if method not in ("GET", "POST"):
            method = "GET"

        try:
            headers = json.loads(skill_row.get("headers_json") or "{}")
            if not isinstance(headers, dict):
                headers = {}
        except json.JSONDecodeError:
            headers = {}
        # 加上友好的 User-Agent，避免 Wikipedia 等公开 API 拦截默认客户端
        headers.setdefault("User-Agent", "ScholarPilot/4.0 (Local Student Workbench)")

        body_str = _fill_template(str(skill_row.get("body_template") or ""), params_dict, url_encode=False)

        async with httpx.AsyncClient(timeout=15.0, trust_env=True, follow_redirects=True) as client:
            if method == "POST":
                # 尝试按 JSON 发送，若不是合法 JSON 则按纯文本发送
                try:
                    json_body = json.loads(body_str) if body_str.strip() else {}
                    resp = await client.post(url, headers=headers, json=json_body)
                except json.JSONDecodeError:
                    resp = await client.post(url, headers=headers, content=body_str.encode("utf-8"))
            else:
                resp = await client.get(url, headers=headers)

        latency_ms = int((time.perf_counter() - start_ts) * 1000)
        raw_text = resp.text[:6000]

        if resp.status_code >= 400:
            err_msg = f"外部接口返回 HTTP {resp.status_code}：{raw_text[:180]}"
            _update_skill_status(conn, skill_id, ok=False, error=err_msg)
            return {
                "ok": False,
                "status_code": resp.status_code,
                "latency_ms": latency_ms,
                "summary": "",
                "raw_preview": raw_text[:1200],
                "error": err_msg,
            }

        # 4. 智能提取友好摘要（兼容维基百科及通用 JSON 返回）
        summary = ""
        try:
            parsed = resp.json()
            if isinstance(parsed, dict):
                if "extract" in parsed and "title" in parsed:
                    summary = f"📚 《{parsed['title']}》：{str(parsed['extract'])[:500]}"
                else:
                    summary = f"🔌 {skill_row['name']} 返回成功：\n{json.dumps(parsed, ensure_ascii=False)[:600]}"
            else:
                summary = f"🔌 {skill_row['name']} 返回成功：\n{str(parsed)[:600]}"
        except Exception:
            summary = f"🔌 {skill_row['name']} 返回成功：\n{raw_text[:600]}"

        _update_skill_status(conn, skill_id, ok=True)
        return {
            "ok": True,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "summary": summary,
            "raw_preview": raw_text[:1500],
            "error": "",
        }
    except Exception as exc:
        latency_ms = int((time.perf_counter() - start_ts) * 1000)
        err_str = str(exc)[:260]
        _update_skill_status(conn, skill_id, ok=False, error=err_str)
        return {
            "ok": False,
            "status_code": 0,
            "latency_ms": latency_ms,
            "summary": "",
            "raw_preview": "",
            "error": err_str,
        }
