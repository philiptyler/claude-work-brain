#!/usr/bin/env python3
"""Block shell commands that write into work-brain notes.

The PHI guard only sees the Write/Edit/MultiEdit tools, so a note written with `cat >`,
`tee`, `sed -i` and the like would skip PHI tagging. PreToolUse hook on Bash; exits 2 to
block. Git commands are allowed. This is a heuristic backstop, not a sandbox.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parents[2]

SEGMENT_SPLIT_RE = re.compile(r"&&|\|\||;|\n")
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?^\s*\2\s*$", re.M | re.S)
REDIRECT_RE = re.compile(r"(?<![<>])(?:\d|&)?>>?\|?\s*(?!&)([^\s;&|<>()]+)")
WRITER_RE = re.compile(
    r"(?:^|[\s(`|])(?:tee|truncate|dd|cp|mv|rsync|install|patch)(?=\s)"
    r"|\bsed\b[^\n]*\s(?:-[a-zA-Z]*i|--in-place)|\bperl\b[^\n]*\s-[a-zA-Z]*i"
)
# A write-mode string ('w', 'a', 'x', or with '+', optionally with r/b/t), as open()'s mode argument:
# the second positional argument, mode=..., or pathlib's .open('w'). Only the mode counts, so a path
# that happens to start with a or w (open('archive/x.md')) is still a read.
WRITE_MODE = r"(?:mode\s*=\s*)?['\"][rbt]*[wax+]"
SCRIPT_WRITE_RE = re.compile(
    r"\b(?:python3?|node|ruby|perl)\b.*(?:\bopen\([^)]*?,\s*" + WRITE_MODE + r"|\.open\(\s*" + WRITE_MODE
    + r"|write_text|write_bytes|writeFile|appendFile|File\.write)",
    re.S,
)
NOTE_REF_RE = re.compile(r"\.md\b|(?:^|[\s/'\"])(?:daily|people|projects|topics)/")
GIT_RE = re.compile(r"(?:\w+=\S*\s+)*git\b")


def _under(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def evaluate(payload: dict, root: Path = ROOT) -> Tuple[int, str]:
    cmd = (payload.get("tool_input") or {}).get("command") or ""
    cwd = payload.get("cwd") or os.getcwd()
    if not (_under(Path(cwd), root) or str(root) in cmd or "work-brain" in cmd):
        return 0, ""
    hits: List[str] = []
    if SCRIPT_WRITE_RE.search(cmd) and NOTE_REF_RE.search(cmd):
        hits.append("an inline script that writes a note")
    for seg in SEGMENT_SPLIT_RE.split(HEREDOC_RE.sub("", cmd)):
        seg = seg.strip()
        if not seg or GIT_RE.match(seg):
            continue
        for m in REDIRECT_RE.finditer(seg):
            target = m.group(1).strip("'\"")
            if not target.endswith(".md"):
                continue
            expanded = Path(os.path.expanduser(target))
            if not expanded.is_absolute() or _under(expanded, root):
                hits.append(f"a redirect into {target}")
        if WRITER_RE.search(seg) and NOTE_REF_RE.search(seg):
            hits.append(f"`{seg[:60]}`")
    if not hits:
        return 0, ""
    return 2, (
        "Bash guard: blocked a shell write to work-brain notes (" + "; ".join(hits) + ").\n"
        "Shell writes skip the PHI tagging check. Use the Write/Edit tools for notes. "
        "Read-only commands and git are fine."
    )


def main() -> int:
    try:
        code, msg = evaluate(json.load(sys.stdin))
    except Exception as e:
        code, msg = 2, f"Bash guard error ({type(e).__name__}: {e}); command blocked."
    if msg:
        print(msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
