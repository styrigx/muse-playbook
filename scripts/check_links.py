#!/usr/bin/env python3
"""SPEC §5：出处链接校验。

查哪些链接：
  - SOURCES.md 里的全部链接（来源池）；
  - 主题节 `### 出处` 部分的全部链接；
  - 任意文件中以「出处：」开头的行（子条出处行）里的链接。
例子、怎么做里的地址（如 localhost、MCP 端点）不是出处，不查。

判定：
  - 失败：404、410、域名解析失败。
  - 警告（重试后仍不通才报）：429、超时、5xx，以及其余非 2xx/3xx（如 403 反爬）、连接或证书错误。
只有失败使退出码非零。
用法：python3 scripts/check_links.py [文件 ...]（缺省查根目录全部 .md）
"""
import concurrent.futures as cf
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = re.compile(r"https?://[^\s<>()\[\]{}「」『』（）【】，。、；：！？\"'`]+")
TRAIL = ".,;:!?…"
SOURCE_LINE = re.compile(r"^\s*(?:[-*]\s+)?出处[:：]")
SECTION = re.compile(r"^## [A-Z]{2}-\d{2} ")
SKIP_HOSTS = re.compile(r"^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|\[::1\])")

TIMEOUT = 20
RETRIES = 3
UA = "Mozilla/5.0 (compatible; muse-playbook-linkcheck/1.0; +https://github.com/styrigx/muse-playbook)"
GH = bool(os.environ.get("GITHUB_ACTIONS"))


def urls_in(text: str):
    for m in URL.finditer(text):
        u = m.group(0).rstrip(TRAIL)
        host = re.sub(r"^https?://", "", u).split("/")[0]
        if not SKIP_HOSTS.match(host):
            yield u


def collect(files):
    found = {}  # url -> first "file:line"
    for f in files:
        whole = f.name == "SOURCES.md"
        in_section = in_source = False
        for no, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("## "):
                in_section = bool(SECTION.match(line))
                in_source = False
            elif line.startswith("### "):
                in_source = in_section and line.strip() == "### 出处"
            if whole or in_source or SOURCE_LINE.match(line):
                for u in urls_in(line):
                    found.setdefault(u, f"{f}:{no}")
    return found


def is_dns_error(e: BaseException) -> bool:
    r = getattr(e, "reason", e)
    return isinstance(r, socket.gaierror)


def probe(url: str):
    """返回 (状态, 说明)。状态 ok / fail / warn。"""
    last = ("warn", "未知")
    for attempt in range(RETRIES):
        for method in ("HEAD", "GET"):
            req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                    return "ok", str(resp.status)
            except urllib.error.HTTPError as e:
                code = e.code
                if code in (404, 410):
                    if method == "HEAD":
                        continue  # 有些站 HEAD 乱报，GET 再确认
                    return "fail", f"HTTP {code}"
                if method == "HEAD" and code in (400, 403, 405, 501):
                    continue
                last = ("warn", f"HTTP {code}")
                if code == 429 or code >= 500:
                    break  # 退避后整体重试
                return last  # 其余 4xx（如 403 反爬）：不重试，记警告
            except urllib.error.URLError as e:
                if is_dns_error(e):
                    return "fail", f"域名解析失败：{e.reason}"
                if isinstance(e.reason, ssl.SSLError):
                    return "warn", f"证书/TLS 错误：{e.reason}"
                last = ("warn", f"连接失败：{e.reason}")
                break
            except (TimeoutError, socket.timeout):
                last = ("warn", "超时")
                break
            except Exception as e:  # noqa: BLE001
                last = ("warn", f"{type(e).__name__}: {e}")
                break
        if attempt < RETRIES - 1:
            time.sleep(2 ** attempt * 3)
    return last


def main(argv):
    files = [Path(a) for a in argv] or sorted(Path(".").glob("*.md"))
    found = collect(files)
    print(f"待查出处链接 {len(found)} 个。")
    fails, warns = [], []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(probe, u): u for u in found}
        for fut in cf.as_completed(futs):
            u = futs[fut]
            status, why = fut.result()
            if status == "fail":
                fails.append((found[u], u, why))
            elif status == "warn":
                warns.append((found[u], u, why))
    for where, u, why in sorted(warns):
        print(f"::warning::{where}: {u} → {why}" if GH else f"警告 {where}: {u} → {why}")
    for where, u, why in sorted(fails):
        print(f"::error::{where}: {u} → {why}" if GH else f"失败 {where}: {u} → {why}")
    print(f"通过 {len(found) - len(fails) - len(warns)}，警告 {len(warns)}，失败 {len(fails)}。")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
