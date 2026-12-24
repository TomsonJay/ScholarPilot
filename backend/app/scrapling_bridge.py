"""
ScholarPilot 透视浏览器抓取桥接脚本
说明：
- 本脚本由 D 盘现成的 Scrapling 虚拟环境（D:\\AntigravityTools\\scrapling-venv）单独运行，
  避免将体积较大的 Playwright / Scrapling 依赖重复塞进主后端环境或占用 C 盘空间。
- 用法：python scrapling_bridge.py <目标网址> [--timeout 35]
- 输出：在标准输出末尾打印一行 UTF-8 编码的 JSON 结果。
"""

import argparse
import io
import json
import sys


def _extract_html_from_response(resp) -> str:
    """从 Scrapling 响应对象中兼容提取完整 HTML 文本。"""
    # 1. 优先读取 html_content（Scrapling 0.5+ 标准属性）
    html = getattr(resp, "html_content", None)
    if isinstance(html, str) and html.strip():
        return html

    # 2. 尝试读取原始字节 body 并按 UTF-8 / GBK 解码
    body = getattr(resp, "body", None)
    if isinstance(body, (bytes, bytearray)) and body:
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return body.decode("gb18030", errors="replace")

    # 3. 兜底读取 text 或直接转字符串
    text = getattr(resp, "text", None)
    if text is not None:
        return str(text)
    return str(resp or "")


def main() -> None:
    # 1. 强制把 Windows 控制台标准输出切换为 UTF-8，避免中文网页乱码
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="ScholarPilot Scrapling 透视抓取桥接器")
    parser.add_argument("url", help="要抓取的目标网页地址")
    parser.add_argument("--timeout", type=int, default=35, help="单次抓取超时秒数")
    args = parser.parse_args()

    url = args.url.strip()
    timeout_sec = max(10, min(90, args.timeout))

    # 2. 延迟导入 Scrapling，并临时把底层打印噪声收进内存缓冲，确保 stdout 只留干净 JSON
    from scrapling.fetchers import Fetcher, StealthyFetcher

    captured_noise = io.StringIO()
    orig_stdout = sys.stdout
    try:
        sys.stdout = captured_noise
        # 优先使用隐身无头浏览器模式，等待网络空闲以完整渲染 Vue/React 动态页面
        try:
            resp = StealthyFetcher.fetch(
                url,
                headless=True,
                network_idle=True,
                timeout=timeout_sec * 1000,
            )
            engine_used = "stealthy"
        except Exception:
            # 若隐身浏览器偶发超时，降级尝试 Scrapling 指纹伪装请求
            resp = Fetcher.get(url, timeout=timeout_sec)
            engine_used = "scrapling_http"
    except Exception as exc:
        sys.stdout = orig_stdout
        print(json.dumps({"ok": False, "error": f"透视引擎抓取失败：{exc}"}, ensure_ascii=False))
        return
    finally:
        sys.stdout = orig_stdout

    # 3. 提取响应状态与 HTML 正文并输出单行 JSON
    html_text = _extract_html_from_response(resp)
    status_code = int(getattr(resp, "status", 200) or 200)
    print(
        json.dumps(
            {
                "ok": True,
                "status": status_code,
                "engine": engine_used,
                "html": html_text,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
