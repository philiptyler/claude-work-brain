"""Parsers for the work-brain vault, shared by brain.py. Read-only; standard library only.

Anything taken from a note that might be printed goes through mask_phi(), so script output
is never less safe than reading the note itself.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hooks"))
import phi_guard as pg  # noqa: E402

ROOT = pg.ROOT
FRONTMATTER_RE = pg.FRONTMATTER_RE
SPAN_RE = pg.SPAN_RE
iter_notes = pg.iter_notes

ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LINK_RE = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
SINCE_RE = re.compile(r"\(since (\d{4}-\d{2}-\d{2})\)")
PRIORITY_RE = re.compile(r"^P[123]$")
DONE_RE = re.compile(r"^done (\d{4}-\d{2}-\d{2})\b")
CHECKBOX_RE = re.compile(r"^\s*- \[([ xX])\] (.*)$")
BULLET_RE = re.compile(r"^(\s*)(?:[-*+]|\d+\.) ")
# A span that SPAN_RE can't parse (broken across lines, odd attributes): mask to end of line.
BROKEN_SPAN_RE = re.compile(r'<span class="phi"[^\n]*')
STRUCK_RE = re.compile(r"~~.*?~~")
DATE_PREFIX_RE = re.compile(r"^\s*- (\d{4}-\d{2}-\d{2})\b")


def mask_phi(text: str) -> str:
    """Replace each PHI span with [PHI:TYPE]. Never returns a span's value."""
    text = SPAN_RE.sub(lambda m: f"[PHI:{m.group(1) or '?'}]", text)
    return BROKEN_SPAN_RE.sub("[PHI:?]", text)


def parse_date(s: Optional[str]) -> Optional[date]:
    if s and ISO_RE.match(s):
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    return None


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


# --- frontmatter and sections -------------------------------------------------------


def _yaml_list(value: str, following: List[str]) -> List[str]:
    value = value.strip()
    if value.startswith("["):
        inner = value.strip("[]")
        items = inner.split(",")
    elif value:
        items = [value]
    else:  # block list on the following lines
        items = []
        for line in following:
            m = re.match(r"^\s*-\s*(.*)$", line)
            if not m:
                break
            items.append(m.group(1))
    return [i.strip().strip("'\"") for i in items if i.strip().strip("'\"")]


def frontmatter(text: str) -> Dict[str, object]:
    """`type`, `aliases` (a list) and `status` from the YAML frontmatter."""
    out: Dict[str, object] = {"type": None, "aliases": [], "status": None}
    m = FRONTMATTER_RE.match(text)
    if not m:
        return out
    lines = m.group(1).split("\n")
    for i, line in enumerate(lines):
        km = re.match(r"^(type|aliases|status):\s*(.*)$", line)
        if not km:
            continue
        key, value = km.groups()
        if key == "aliases":
            out["aliases"] = _yaml_list(value, lines[i + 1:])
        else:
            out[key] = value.strip().strip("'\"") or None
    return out


def body_start(text: str) -> int:
    """Line index (0-based) of the first line after the frontmatter."""
    m = FRONTMATTER_RE.match(text)
    return text.count("\n", 0, m.end()) if m else 0


def h1(text: str) -> Optional[str]:
    m = re.search(r"^# (.+)$", text, re.M)
    return m.group(1).strip() if m else None


def section_lines(text: str) -> Dict[str, List[Tuple[int, str]]]:
    """`## heading` -> [(1-based line number, line)]. Deeper headings stay inside their section."""
    out: Dict[str, List[Tuple[int, str]]] = {}
    current = ""
    lines = text.split("\n")
    in_fence = False
    for i in range(body_start(text), len(lines)):
        line = lines[i]
        if line.startswith(("```", "~~~")):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            current = line[3:].strip()
            out.setdefault(current, [])
            continue
        out.setdefault(current, []).append((i + 1, line))
    return out


def sections(text: str) -> Dict[str, List[str]]:
    """`## heading` -> lines. Text before the first `##` is under ''."""
    return {k: [line for _, line in v] for k, v in section_lines(text).items()}


def find_section(text: str, *names: str) -> List[Tuple[int, str]]:
    secs = section_lines(text)
    for name in names:
        for heading, lines in secs.items():
            if heading.lower() == name.lower():
                return lines
    return []


# --- links ------------------------------------------------------------------------------


def links(text: str) -> List[Tuple[str, str, Optional[str]]]:
    """(folder, slug, label) for every wikilink. Handles `\\|` (in tables) and `|`."""
    out = []
    for m in LINK_RE.finditer(text):
        parts = re.split(r"\\?\|", m.group(1), maxsplit=1)
        target = parts[0].split("#", 1)[0].strip()
        label = parts[1].strip() if len(parts) > 1 else None
        folder, _, slug = target.rpartition("/")
        out.append((folder, slug, label))
    return out


def link_keys(text: str) -> set:
    """{"people/sarah-chen", ...} for the links in text."""
    return {f"{f}/{s}" if f else s for f, s, _ in links(text)}


# --- todo.md ------------------------------------------------------------------------------


def parse_todo_line(line: str) -> Dict[str, object]:
    """Split `- [ ] task — owner — due — priority — source[ — done YYYY-MM-DD ...]`.

    Returns {"unparsed": True, "raw": line} rather than guessing when the shape is off.
    The task itself may contain ` — `; the priority field anchors the split.
    """
    m = CHECKBOX_RE.match(line)
    if not m:
        return {"unparsed": True, "raw": line}
    checked = m.group(1) != " "
    parts = [p.strip() for p in m.group(2).split(" — ")]
    idx = next((i for i in range(len(parts) - 1, -1, -1) if PRIORITY_RE.match(parts[i])), None)
    if idx is None or idx < 3 or idx + 1 >= len(parts):
        return {"unparsed": True, "raw": line}
    owner, due = parts[idx - 2], parts[idx - 1]
    if not (owner == "me" or owner.startswith("[[people/")):
        return {"unparsed": True, "raw": line}
    if not (due == "none" or parse_date(due)):
        return {"unparsed": True, "raw": line}
    source = parts[idx + 1]
    rest = " — ".join(parts[idx + 2:])
    done = None
    if rest:
        dm = DONE_RE.match(rest)
        if not dm:
            return {"unparsed": True, "raw": line}
        done = dm.group(1)
    sm = re.search(r"\[\[daily/(\d{4}-\d{2}-\d{2})", source)
    return {
        "unparsed": False,
        "checked": checked,
        "task": " — ".join(parts[:idx - 2]),
        "owner": owner,
        "due": None if due == "none" else due,
        "priority": parts[idx],
        "source": source,
        "source_date": sm.group(1) if sm else None,
        "done": done,
        "raw": line,
    }


# --- people pages ----------------------------------------------------------------------------


def parse_threads(page_text: str) -> List[Dict[str, object]]:
    """Unchecked `- [ ]` lines under `## Open threads`: kind (owe / owed / other), text, since."""
    out = []
    for lineno, line in find_section(page_text, "Open threads"):
        m = CHECKBOX_RE.match(line)
        if not m or m.group(1) != " ":
            continue
        text = m.group(2).strip()
        low = text.lower()
        if low.startswith("i owe"):
            kind = "owe"
        elif low.startswith("they owe me"):
            kind = "owed"
        else:
            kind = "other"
        sm = SINCE_RE.search(text)
        out.append({"kind": kind, "text": text, "since": sm.group(1) if sm else None, "line": lineno})
    return out


TABLE_ROW_RE = re.compile(r"^\|\s*(.*?)\s*\|\s*(\d+)\s*\|\s*([^|]*?)\s*\|\s*$")


def parse_people_table(page_text: str) -> List[Dict[str, object]]:
    """Rows of a topic's `## People who know` table: slug, label, mentions, last."""
    out = []
    for lineno, line in find_section(page_text, "People who know"):
        m = TABLE_ROW_RE.match(line.strip())
        if not m:
            continue
        people = [(s, lbl) for f, s, lbl in links(m.group(1)) if f == "people"]
        if not people:
            continue
        slug, label = people[0]
        out.append({
            "slug": slug,
            "label": label,
            "mentions": int(m.group(2)),
            "last": m.group(3) if parse_date(m.group(3)) else None,
            "line": lineno,
        })
    return out


def dated_entries(page_text: str, *names: str) -> List[Tuple[int, str]]:
    """`- YYYY-MM-DD — ...` lines in the named section (a page's log)."""
    return [(n, line) for n, line in find_section(page_text, *names) if DATE_PREFIX_RE.match(line)]


def field_line(page_text: str, name: str) -> Optional[str]:
    """The value of a `- **Name:** value` line."""
    m = re.search(rf"^- \*\*{re.escape(name)}:\*\*[ \t]*(.*)$", page_text, re.M)
    return m.group(1).strip() if m else None


def open_question(line: str) -> Optional[str]:
    """An open-questions bullet with its struck-through (`~~`) parts removed, or None if resolved.

    A line with no `~~` is open. A line with some is open only if what's left still asks something.
    """
    if not BULLET_RE.match(line):
        return None
    if "~~" not in line:
        return line.strip()
    left = re.sub(r"\s+", " ", STRUCK_RE.sub("", line)).strip()
    return left if "?" in left else None


# --- daily notes ------------------------------------------------------------------------------


@dataclass
class Block:
    section: str
    date: str
    text: str  # the block's own lines
    context: str = ""  # ### heading and parent bullets, for term matching
    line: int = 0
    link_keys: set = field(default_factory=set)


def blocks(daily_text: str, day: str) -> List[Block]:
    """Bullet and paragraph blocks of a daily note, tagged with section and date.

    Each bullet (with its wrapped continuation lines) is its own block; its parent bullets
    and the `###` heading above it become its context.
    """
    out: List[Block] = []
    for section, lines in section_lines(daily_text).items():
        sub = ""
        stack: List[Tuple[int, str]] = []  # (indent, text) of open parent bullets
        cur: Optional[Block] = None

        def flush():
            nonlocal cur
            if cur is not None and cur.text.strip():
                cur.link_keys = link_keys(cur.text)
                out.append(cur)
            cur = None

        for lineno, line in lines:
            if not line.strip():
                flush()
                continue
            if line.startswith("#"):
                flush()
                stack = []
                sub = line.lstrip("#").strip()
                continue
            bm = BULLET_RE.match(line)
            if bm:
                flush()
                indent = len(bm.group(1).expandtabs(4))
                while stack and stack[-1][0] >= indent:
                    stack.pop()
                ctx = "\n".join([sub] + [t for _, t in stack])
                cur = Block(section, day, line.strip(), ctx, lineno)
                stack.append((indent, line.strip()))
            elif cur is not None and (line.startswith((" ", "\t")) or not stack):
                cur.text += "\n" + line.strip()  # continuation or paragraph line
            else:
                flush()
                stack = []
                cur = Block(section, day, line.strip(), sub, lineno)
        flush()
    return out


def daily_notes(root: Path, until: Optional[str] = None) -> List[Tuple[str, Path]]:
    """(date, path) of daily notes, oldest first, up to and including `until`."""
    out = []
    for p in sorted((root / "daily").glob("*.md")):
        if parse_date(p.stem) and (until is None or p.stem <= until):
            out.append((p.stem, p))
    return out


def block_keys(b: Block) -> set:
    """Pages a daily-note block is about: its own links plus those of its parent bullets and heading."""
    return b.link_keys | link_keys(b.context)


def history(root: Path, key: str) -> List[Block]:
    """Daily-note blocks about a page, oldest first. Daily notes are the only place history is written."""
    return [b for day, path in daily_notes(root) for b in blocks(read(path), day) if key in block_keys(b)]


MENTION_FOLDERS = ("topics", "projects", "dev-tools")


def mention_tables(root: Path) -> Dict[str, Dict[str, Dict[str, object]]]:
    """{topic or project key: {person slug: {"mentions": days, "last": date}}}, from daily notes.

    A person is credited with a day for a page when a block about that page (see block_keys) is
    also about the person. Replaces the hand-kept "People who know" tables.
    """
    days: Dict[str, Dict[str, set]] = {}
    for day, path in daily_notes(root):
        for b in blocks(read(path), day):
            keys = block_keys(b)
            people = {k[len("people/"):] for k in keys if k.startswith("people/")}
            for k in keys:
                if people and k.split("/", 1)[0] in MENTION_FOLDERS:
                    for slug in people:
                        days.setdefault(k, {}).setdefault(slug, set()).add(day)
    return {k: {s: {"mentions": len(d), "last": max(d)} for s, d in v.items()} for k, v in days.items()}


def ranked_rows(table: Dict[str, Dict[str, object]]) -> List[Dict[str, object]]:
    """A mention table as rows, most mentions first, then most recent, then slug."""
    rows = [dict(slug=s, **v) for s, v in table.items()]
    rows.sort(key=lambda r: r["slug"])
    rows.sort(key=lambda r: r["last"], reverse=True)
    rows.sort(key=lambda r: r["mentions"], reverse=True)
    return rows


# --- archive ------------------------------------------------------------------------------------

ARCHIVE_DIR = "archive"
ARCHIVE_HEADING_RE = re.compile(r"^## \[\[([^\[\]|\\]+)")


def archived_log(root: Path, key: str) -> List[Tuple[str, str, str]]:
    """(date, text, archive file) for a page's frozen log lines in archive/logs/YYYY-MM.md."""
    out = []
    for p in sorted((root / ARCHIVE_DIR / "logs").glob("*.md")):
        current = None
        for line in read(p).split("\n"):
            hm = ARCHIVE_HEADING_RE.match(line)
            if hm:
                current = hm.group(1).strip()
                continue
            dm = DATE_PREFIX_RE.match(line)
            if dm and current == key:
                out.append((dm.group(1), line.strip(), p.relative_to(root).as_posix()))
    return out


def done_to_archive(todo_text: str, today: date) -> Dict[str, List[int]]:
    """{"YYYY-MM": [line, ...]} of checked todos under ## Done from months before today's."""
    month = today.isoformat()[:7]
    out: Dict[str, List[int]] = {}
    for lineno, line in find_section(todo_text, "Done"):
        t = parse_todo_line(line)
        if not t["unparsed"] and t["checked"] and t["done"] and t["done"][:7] < month:
            out.setdefault(t["done"][:7], []).append(lineno)
    return out


# --- pages --------------------------------------------------------------------------------------

FOLDERS = {"people": "person", "projects": "project", "topics": "topic", "dev-tools": "tool"}


@dataclass
class Page:
    folder: str
    slug: str
    path: Path
    text: str
    title: str
    aliases: List[str]

    @property
    def key(self) -> str:
        return f"{self.folder}/{self.slug}"

    @property
    def kind(self) -> str:
        return FOLDERS[self.folder]

    def link(self) -> str:
        return f"[[{self.key}|{self.title}]]"


def pages(root: Path, folders: Tuple[str, ...] = tuple(FOLDERS)) -> Iterator[Page]:
    for folder in folders:
        for p in sorted((root / folder).glob("*.md")):
            text = read(p)
            fm = frontmatter(text)
            yield Page(folder, p.stem, p, text, h1(text) or p.stem, list(fm["aliases"]))


def page_names(page: Page) -> List[Tuple[str, str]]:
    """(name, via) pairs a page answers to: slug, slug as words, H1, aliases."""
    names = [(page.slug, "slug"), (page.slug.replace("-", " "), "slug"), (page.title, "title")]
    names += [(a, "alias") for a in page.aliases]
    return names
