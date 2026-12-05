#!/usr/bin/env python3
"""SPEC §2：主题节（## XX-NN 标题）内的三级标题须逐字为固定八个、顺序不变。

只查主题节层级；子条（列表项）不查。旧格式文件没有主题节，自然跳过。
用法：python3 scripts/check_headings.py [文件 ...]（缺省查根目录全部 .md）
"""
import os
import re
import sys
from pathlib import Path

SECTION = re.compile(r"^## ([A-Z]{2}-\d{2}) \S")
H2 = re.compile(r"^## ")
H3 = re.compile(r"^### ")
FENCE = re.compile(r"^\s*(```|~~~)")

EXPECTED = [
    "### 要解决的问题",
    "### 原理",
    "### 操作规范",
    "### 子条",
    "EXAMPLE",
    "### 验证标准",
    "### 边界与风险",
    "### 出处",
]
EXAMPLE_OK = re.compile(r"^### 完整示例（(实跑于 \d{4}-\d{2}-\d{2}|待实跑补充)）$")


def check_file(path: Path) -> tuple[list[str], int]:
    errors = []
    sections = []  # (id, line_no, [(line_no, h3)])
    ids = {}
    cur = None
    in_fence = False
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.rstrip()
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if H2.match(line):
            m = SECTION.match(line)
            cur = None
            if m:
                sid = m.group(1)
                if sid in ids:
                    errors.append(f"{path}:{no}: 节编号 {sid} 重复（首见于第 {ids[sid]} 行）")
                ids.setdefault(sid, no)
                cur = (sid, no, [])
                sections.append(cur)
            continue
        if cur is not None and H3.match(line):
            cur[2].append((no, line))

    for sid, no, h3s in sections:
        got = [h for _, h in h3s]
        if len(got) != len(EXPECTED):
            errors.append(
                f"{path}:{no}: {sid} 有 {len(got)} 个三级标题，应为 8 个：{' / '.join(got) or '（无）'}"
            )
        for i, exp in enumerate(EXPECTED):
            if i >= len(h3s):
                label = "### 完整示例（…）" if exp == "EXAMPLE" else exp
                errors.append(f"{path}:{no}: {sid} 缺第 {i + 1} 部分「{label}」")
                continue
            ln, h = h3s[i]
            ok = EXAMPLE_OK.match(h) if exp == "EXAMPLE" else h == exp
            if not ok:
                want = "### 完整示例（实跑于 YYYY-MM-DD）或 ### 完整示例（待实跑补充）" if exp == "EXAMPLE" else exp
                errors.append(f"{path}:{ln}: {sid} 第 {i + 1} 部分应为「{want}」，实为「{h}」")
        for ln, h in h3s[len(EXPECTED):]:
            errors.append(f"{path}:{ln}: {sid} 多出三级标题「{h}」")
    return errors, len(sections)


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted(Path(".").glob("*.md"))
    all_errors, total = [], 0
    for f in files:
        errs, n = check_file(f)
        all_errors += errs
        total += n
    for e in all_errors:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else e)
    print(f"共查 {total} 个主题节，{len(all_errors)} 处不合格。")
    return 1 if all_errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
