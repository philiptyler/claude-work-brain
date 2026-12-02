#!/usr/bin/env python3
"""Read-only lookups over the work-brain vault, so skills read a few hundred tokens of
output instead of whole files. Never writes notes. Anything printed from a note goes
through mask_phi().

    brain.py today   [--date YYYY-MM-DD] [--full]
    brain.py who     <term> [<term> ...] [--top N]
    brain.py context <name> [--log N] [--full]
    brain.py history <name> [--limit N] [--since YYYY-MM-DD] [--archived] [--full]
    brain.py resolve <name> [<name> ...] [--type person|project|topic]
    brain.py directory <name> [<name> ...] [--limit N]   (your org's directory export, not notes)
    brain.py prs     [--since YYYY-MM-DD|YYYY-MM-DDTHH:MMZ]   (GitHub via gh, read-only)
    brain.py prs     --open                                   (open-PR snapshot, for /today)

Every command takes --json (for tests) and --root PATH (defaults to the vault).
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brainlib as bl  # noqa: E402

RECENT_DAILIES = 5
STALE_DAYS = 7
CLIP = 180


def clip(text: str, full: bool, width: int = CLIP) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if full or len(text) <= width:
        return text
    return text[:width].rsplit(" ", 1)[0] + " …"


def all_pages(root: Path, kinds: Optional[List[str]] = None) -> List[bl.Page]:
    folders = tuple(f for f, k in bl.FOLDERS.items() if not kinds or k in kinds)
    return list(bl.pages(root, folders))


# --- resolve --------------------------------------------------------------------------------

VIA_RANK = {"slug": 0, "title": 1, "alias": 2, "prefix": 3, "difflib": 4}


def _candidates(hits: List[tuple]) -> List[Dict[str, object]]:
    """Dedupe (page, via, name) hits by page, keeping the strongest reason."""
    best: Dict[str, tuple] = {}
    for page, via, name in hits:
        if page.key not in best or VIA_RANK[via] < VIA_RANK[best[page.key][1]]:
            best[page.key] = (page, via, name)
    return [{"key": p.key, "title": p.title, "link": p.link(), "via": via, "matched": name}
            for p, via, name in sorted(best.values(), key=lambda h: (VIA_RANK[h[1]], h[0].key))]


def resolve_one(pages: List[bl.Page], name: str) -> Dict[str, object]:
    q = name.strip().lower()
    out: Dict[str, object] = {"name": name, "status": "none", "candidates": [], "also": []}
    if not q:
        return out
    named = [(p, n, via) for p in pages for n, via in bl.page_names(p)]

    exact = _candidates([(p, via, n) for p, n, via in named if n.lower() == q])
    if exact:
        strong = [c for c in exact if c["via"] in ("slug", "title")]
        if len(exact) == 1 or len(strong) == 1:
            win = exact[0] if len(exact) == 1 else strong[0]
            out.update(status="exact", candidates=[win], also=[c for c in exact if c is not win])
        else:
            out.update(status="ambiguous", candidates=exact)
        return out

    if len(q) >= 2:
        def prefixed(n: str) -> bool:
            low = n.lower()
            return low.startswith(q) or any(w.startswith(q) for w in re.split(r"[\s\-/]+", low))

        pre = _candidates([(p, "prefix", n) for p, n, _ in named if prefixed(n)])
        if pre:
            out.update(status="fuzzy" if len(pre) == 1 else "ambiguous", candidates=pre)
            return out

    if len(q) < 4:  # difflib pairs short names too easily ("zed" ~ "ed" is 0.8)
        return out
    lowered: Dict[str, List[tuple]] = {}
    for p, n, _ in named:
        lowered.setdefault(n.lower(), []).append((p, n))
    close = difflib.get_close_matches(q, list(lowered), n=10, cutoff=0.8)
    fuzzy = _candidates([(p, "difflib", n) for c in close for p, n in lowered[c]])
    if fuzzy:
        out.update(status="fuzzy" if len(fuzzy) == 1 else "ambiguous", candidates=fuzzy)
    return out


def cmd_resolve(root: Path, names: List[str], kinds: Optional[List[str]] = None) -> Dict[str, object]:
    pages = all_pages(root, kinds)
    return {"results": [resolve_one(pages, n) for n in names]}


def _resolve_line(r: Dict[str, object]) -> str:
    def fmt(c):
        return f'{c["link"]} ({c["via"]} "{c["matched"]}")'
    line = f'- {r["name"]}: {r["status"]}'
    if r["candidates"]:
        line += " → " + ", ".join(fmt(c) for c in r["candidates"])
    if r["also"]:
        line += "; also via alias: " + ", ".join(c["link"] for c in r["also"])
    return line


def render_resolve(data: Dict[str, object]) -> str:
    return "\n".join(_resolve_line(r) for r in data["results"])


# --- directory -----------------------------------------------------------------------------------

# The directory is an optional export of your org's people list (gitignored): a .tsv/.txt or .csv
# with a header row. Columns are matched by header name, in any order: first_name, last_name, title,
# location, email (a single "name" column works too). Set its file name in brain.config.json.
DIRECTORY_FILE = "directory.tsv"
DIRECTORY_RANK = {"full": 0, "first+last": 1, "last": 2, "first": 3, "fuzzy": 4}
COLUMN_ALIASES = {
    "first": ("first_name", "first name", "firstname", "given name", "given_name"),
    "last": ("last_name", "last name", "lastname", "surname", "family name", "family_name"),
    "name": ("name", "full name", "full_name", "display name", "display_name"),
    "title": ("title", "job title", "job_title", "position", "role"),
    "location": ("location", "office", "city", "site"),
    "email": ("email", "e-mail", "email address", "mail", "work email"),
}


def config(root: Path) -> Dict[str, object]:
    """brain.config.json at the vault root ({} if missing). Shared with the guard."""
    return bl.pg.load_config(root)


def directory_file(root: Path) -> str:
    d = config(root).get("directory")
    name = d.get("file") if isinstance(d, dict) else None
    return name if isinstance(name, str) and name.strip() else DIRECTORY_FILE


def directory_priority(root: Path) -> List[str]:
    """Title substrings to sort first ("Platform", "Engineering"): usually your own team."""
    d = config(root).get("directory")
    raw = d.get("priority_titles") if isinstance(d, dict) else None
    if isinstance(raw, str):
        raw = [raw]
    return [s for s in (raw or []) if isinstance(s, str) and s.strip()]


def load_directory(root: Path) -> List[Dict[str, str]]:
    import csv
    path = root / directory_file(root)
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    delim = "," if path.suffix.lower() == ".csv" else "\t"
    reader = csv.reader(text.splitlines(), delimiter=delim)
    header = [h.strip().lower() for h in next(reader, [])]
    idx = {}
    for key, names in COLUMN_ALIASES.items():
        idx[key] = next((header.index(n) for n in names if n in header), None)
    if idx["first"] is None and idx["name"] is None:  # no recognizable header: the original 5-column order
        idx = {"first": 0, "last": 1, "title": 2, "location": 3, "email": 4, "name": None}
    rows = []
    for cols in reader:
        get = lambda k: (cols[idx[k]].strip() if idx.get(k) is not None and idx[k] < len(cols) else "")  # noqa: E731
        first, last = get("first"), get("last")
        if not (first or last) and get("name"):
            first, _, last = get("name").partition(" ")
        if first or last:
            rows.append({"name": f"{first} {last}".strip(), "first": first, "last": last,
                         "title": get("title"), "location": get("location"), "email": get("email").lower()})
    return rows


def directory_one(rows: List[Dict[str, str]], name: str, limit: int,
                  priority: Optional[List[str]] = None) -> Dict[str, object]:
    """Match a (possibly dictated or first-name-only) name against the directory.
    Titles containing a `priority_titles` entry sort first: usually your own team."""
    words = name.lower().split()
    out: Dict[str, object] = {"name": name, "total": 0, "matches": []}
    if not words:
        return out
    q = " ".join(words)

    def close(a: str, b: str) -> bool:
        return len(a) >= 4 and len(b) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8

    hits = []
    for r in rows:
        full, first, last = r["name"].lower(), r["first"].lower(), r["last"].lower()
        given = first.split()[0] if first else ""
        surnames = [last] + re.split(r"[\s\-]+", last)  # "Rodriguez" finds "Rodriguez-Fuentes"
        if full == q:
            via = "full"
        elif len(words) > 1 and given == words[0] and words[-1] in surnames:
            via = "first+last"
        elif len(words) == 1 and q in surnames:
            via = "last"
        elif len(words) == 1 and given == q:
            via = "first"
        # dictation misspellings: "Sara Chenn" ~ "Sarah Chen", "Jon Smyth" ~ "John Smith"
        elif len(words) > 1 and (given == words[0] or close(words[0], given)) \
                and any(s == words[-1] or close(words[-1], s) for s in surnames):
            via = "fuzzy"
        elif len(words) == 1 and (close(q, given) or close(q, last)):
            via = "fuzzy"
        else:
            continue
        hits.append(dict(r, via=via))
    prio = [p.lower() for p in (priority or [])]
    hits.sort(key=lambda h: (DIRECTORY_RANK[h["via"]], not any(p in h["title"].lower() for p in prio),
                             h["name"].lower()))
    out.update(total=len(hits), matches=hits[:limit])
    return out


def cmd_directory(root: Path, names: List[str], limit: int = 8) -> Dict[str, object]:
    rows = load_directory(root)
    prio = directory_priority(root)
    return {"file": directory_file(root), "loaded": len(rows),
            "results": [directory_one(rows, n, limit, prio) for n in names]}


def render_directory(data: Dict[str, object]) -> str:
    if not data["loaded"]:
        return (f'No directory found ({data["file"]} missing or empty). It\'s optional: '
                "see \"People directory\" in README.md.")
    lines = []
    for r in data["results"]:
        lines.append(f'- {r["name"]}: {r["total"]} match{"" if r["total"] == 1 else "es"}'
                     + (f' (showing {len(r["matches"])})' if r["total"] > len(r["matches"]) else ""))
        lines += [f'  - {m["name"]} — {m["title"] or "no title"} — {m["location"] or "no location"}'
                  f' — {m["email"]} ({m["via"]})' for m in r["matches"]]
    return "\n".join(lines)


# --- context --------------------------------------------------------------------------------


def _span(lines: List[tuple]) -> Optional[str]:
    nums = [n for n, line in lines if line.strip()]
    return f"L{nums[0]}–L{nums[-1]}" if nums else None


def find_page(root: Path, name: str):
    """(page or None, resolve result). A path or key like `topics/drg` matches directly."""
    pages = all_pages(root)
    target = re.sub(r"\.md$", "", name.strip().strip("[]").split("|")[0])
    direct = [p for p in pages if p.key == target]
    res = {"name": name, "status": "exact", "candidates": [{"key": direct[0].key}]} if direct \
        else resolve_one(pages, name)
    if res["status"] not in ("exact", "fuzzy") or len(res["candidates"]) != 1:
        return None, res
    return next(p for p in pages if p.key == res["candidates"][0]["key"]), res


def history_entries(root: Path, key: str, full: bool = False) -> List[Dict[str, object]]:
    return [{"date": b.date, "section": b.section, "source": f"[[daily/{b.date}]]", "line": b.line,
             "text": clip(bl.mask_phi(b.text), full)} for b in bl.history(root, key)]


def people_rows(root: Path, key: str, people: Dict[str, bl.Page]) -> List[Dict[str, object]]:
    rows = bl.ranked_rows(bl.mention_tables(root).get(key, {}))
    return [dict(r, link=people[r["slug"]].link() if r["slug"] in people else f'[[people/{r["slug"]}]]')
            for r in rows]


def cmd_context(root: Path, name: str, n_log: int = 5, full: bool = False) -> Dict[str, object]:
    page, res = find_page(root, name)
    out: Dict[str, object] = {"resolve": res}
    if page is None:
        return out
    text = page.text
    secs = bl.section_lines(text)
    out.update(key=page.key, kind=page.kind, title=page.title, path=page.path.relative_to(root).as_posix(),
               aliases=[bl.mask_phi(a) for a in page.aliases],
               sections={h: _span(ls) for h, ls in secs.items() if h})
    out["history"] = history_entries(root, page.key, full)[-n_log:] if n_log else []

    if page.kind == "person":
        out["fields"] = {f: bl.mask_phi(v) for f in ("Role", "Directory", "Team/pod", "Communication style")
                         if (v := bl.field_line(text, f)) is not None}
        out["threads"] = [dict(t, text=bl.mask_phi(t["text"])) for t in bl.parse_threads(text)]
    else:
        people = {p.slug: p for p in all_pages(root, ["person"])}
        out["people"] = people_rows(root, page.key, people)
    if page.kind == "project":
        out["status"] = bl.frontmatter(text)["status"]
        out["open_questions"] = [{"line": n, "text": clip(bl.mask_phi(q), full)}
                                 for n, line in bl.find_section(text, "Open questions")
                                 if (q := bl.open_question(line))]
        out["stakeholders"] = [{"line": n, "text": clip(bl.mask_phi(line.strip()), full)}
                               for n, line in bl.find_section(text, "Stakeholders") if line.strip()]
    return out


def cmd_history(root: Path, name: str, limit: int = 30, since: Optional[str] = None,
                archived: bool = False, full: bool = False) -> Dict[str, object]:
    page, res = find_page(root, name)
    out: Dict[str, object] = {"resolve": res}
    if page is None:
        return out
    entries = history_entries(root, page.key, full)
    if archived:
        entries += [{"date": d, "section": "archived log", "source": f"[[{src[:-3]}]]", "line": None,
                     "text": clip(bl.mask_phi(re.sub(r"^- \d{4}-\d{2}-\d{2} — ", "", t)), full)}
                    for d, t, src in bl.archived_log(root, page.key)]
        entries.sort(key=lambda e: (e["date"], e["section"] == "archived log"))
    if since:
        entries = [e for e in entries if e["date"] >= since]
    out.update(key=page.key, title=page.title, kind=page.kind, total=len(entries),
               entries=entries[-limit:] if limit else entries)
    return out


def render_history(d: Dict[str, object]) -> str:
    if "key" not in d:
        return _resolve_line(d["resolve"]) + "\nNo single page matched; pass a more specific name or a path."
    lines = [f'# history: {d["title"]} ({d["kind"]}) — [[{d["key"]}]]']
    if d["resolve"]["status"] == "fuzzy":
        lines.append(f'_Fuzzy match for "{d["resolve"]["name"]}"._')
    shown = len(d["entries"])
    lines.append(f'{d["total"]} entries' + (f' (last {shown}; use --limit 0 for all)' if shown < d["total"] else ""))
    for e in d["entries"]:
        where = f'{e["source"]}' + (f' L{e["line"]}' if e["line"] else "")
        lines.append(f'- {e["date"]} [{e["section"]}] {e["text"].lstrip("- ")} — {where}')
    return "\n".join(lines)


def render_context(d: Dict[str, object]) -> str:
    if "key" not in d:
        return _resolve_line(d["resolve"]) + "\nNo single page matched; pass a more specific name or a path."
    lines = [f'# {d["title"]} ({d["kind"]}) — {d["path"]}']
    if d["resolve"]["status"] == "fuzzy":
        lines.append(f'_Fuzzy match for "{d["resolve"]["name"]}"; confirm before editing._')
    if d["aliases"]:
        lines.append("aliases: " + ", ".join(d["aliases"]))
    lines.append("sections: " + "; ".join(f"{h} {s}" for h, s in d["sections"].items() if s))
    if d["kind"] == "person":
        lines += [f"- **{k}:** {v}" for k, v in d["fields"].items()]
        lines.append(f'## Open threads ({len(d["threads"])})')
        lines += [f'- L{t["line"]} [{t["kind"]}] {t["text"]}' for t in d["threads"]]
    if d["kind"] == "project":
        lines.append(f'status: {d["status"] or "unknown"}')
        lines.append(f'## Open questions ({len(d["open_questions"])})')
        lines += [f'- L{q["line"]} {q["text"].lstrip("- ")}' for q in d["open_questions"]]
        lines.append("## Stakeholders")
        lines += [f'- L{s["line"]} {s["text"].lstrip("- ")}' for s in d["stakeholders"]]
    if d["kind"] != "person":
        top = d["people"][:8]
        more = f', showing {len(top)}' if len(top) < len(d["people"]) else ""
        lines.append(f'## People who know ({len(d["people"])}{more}; from daily notes)')
        lines += [f'- {r["link"]} {r["mentions"]}, last {r["last"]}' for r in top]
    lines.append(f'## Last {len(d["history"])} daily-note mentions (brain.py history for more)')
    lines += [f'- {e["date"]} [{e["section"]}] {e["text"].lstrip("- ")}' for e in d["history"]]
    return "\n".join(lines)


# --- today ------------------------------------------------------------------------------------

TIERS = ["overdue", "due-today", "P1", "this-week", "P2", "P3"]


def cmd_today(root: Path, day: date, full: bool = False) -> Dict[str, object]:
    iso = day.isoformat()
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    recent = bl.daily_notes(root, until=iso)[-RECENT_DAILIES:]
    recent_links = set()
    for _, p in recent:
        recent_links |= bl.link_keys(bl.read(p))

    def age(since: Optional[str]) -> Optional[int]:
        d = bl.parse_date(since)
        return (day - d).days if d else None

    def mentioned(text: str) -> bool:
        keys = {k for k in bl.link_keys(text) if not k.startswith("daily/")}
        return bool(keys & recent_links)

    items, unparsed, checked_open = [], [], []
    todo = root / "todo.md"
    todo_text = bl.read(todo) if todo.is_file() else ""
    for lineno, line in bl.find_section(todo_text, "Open"):
        if not line.strip():
            continue
        t = bl.parse_todo_line(line)
        if t["unparsed"]:
            unparsed.append(lineno)
            continue
        if t["checked"]:
            checked_open.append(lineno)
            continue
        due = bl.parse_date(t["due"])
        signals = []
        if due and due < day:
            signals.append("overdue")
        elif due == day:
            signals.append("due-today")
        elif due and monday <= due <= sunday:
            signals.append("this-week")
        a = age(t["source_date"])
        stale = bool(due and due < day) or (a is not None and a > STALE_DAYS and not mentioned(t["task"]))
        if stale:
            signals.append("stale")
        tier = min((TIERS.index(s) for s in signals + [t["priority"]] if s in TIERS), default=len(TIERS))
        items.append({
            "line": lineno, "task": clip(bl.mask_phi(t["task"]), full), "owner": bl.mask_phi(t["owner"]),
            "due": t["due"], "priority": t["priority"], "age": a, "signals": signals,
            "source": t["source"], "tier": tier,
        })
    items.sort(key=lambda i: (i["tier"], i["due"] or "9999-99-99", -(i["age"] or 0), i["line"]))

    threads: Dict[str, List[Dict[str, object]]] = {"owe": [], "owed": [], "other": []}
    for page in bl.pages(root, ("people",)):
        for t in bl.parse_threads(page.text):
            a = age(t["since"])
            text = re.sub(r"^(I owe|They owe me):\s*", "", t["text"], flags=re.I)
            text = bl.SINCE_RE.sub("", text).replace("  ", " ")
            threads[t["kind"]].append({
                "person": page.link(), "text": clip(bl.mask_phi(text), full), "since": t["since"], "age": a,
                "stale": a is not None and a > STALE_DAYS and page.key not in recent_links,
                "where": f"{page.key}.md:{t['line']}",
            })
    for group in threads.values():
        group.sort(key=lambda t: t["since"] or "9999")
    return {
        "date": iso, "weekday": day.strftime("%A"),
        "week": [monday.isoformat(), sunday.isoformat()],
        "recent_dailies": [d for d, _ in recent],
        "items": items, "threads": threads,
        "unparsed": unparsed, "checked_in_open": checked_open,
        "archive_due": bl.done_to_archive(todo_text, day),
    }


def render_today(d: Dict[str, object]) -> str:
    lines = [f'# today {d["date"]} ({d["weekday"]})',
             f'week {d["week"][0]}..{d["week"][1]} · recent daily: {", ".join(d["recent_dailies"]) or "none"}',
             f'## Ranked todos ({len(d["items"])})']
    for n, i in enumerate(d["items"], 1):
        tags = [s for s in i["signals"] if s != "stale"]
        if i["due"] and "due-today" not in tags:
            tags = [f"{t} {i['due']}" if t in ("overdue", "this-week") else t for t in tags] or [f"due {i['due']}"]
        tags.append(i["priority"])
        if "stale" in i["signals"]:
            tags.append("stale")
        if i["age"] is not None:
            tags.append(f'{i["age"]}d')
        owner = "" if i["owner"] == "me" else f' — owner {i["owner"]}'
        lines.append(f'{n}. [{" · ".join(tags)}] {i["task"]}{owner} — {i["source"]} (todo.md:{i["line"]})')
    for kind, title in (("owe", "I owe"), ("owed", "Waiting on"), ("other", "Other open threads")):
        group = d["threads"][kind]
        lines.append(f"## {title} ({len(group)})")
        for t in group:
            since = f' (since {t["since"]}, {t["age"]}d{", stale" if t["stale"] else ""})' if t["since"] else ""
            lines.append(f'- {t["person"]}: {t["text"]}{since} ({t["where"]})')
    lines.append(f'unparsed todo lines: {len(d["unparsed"])}'
                 + (" (" + ", ".join(f"todo.md:{n}" for n in d["unparsed"]) + ")" if d["unparsed"] else ""))
    if d["checked_in_open"]:
        lines.append("checked but still under ## Open: " + ", ".join(f"todo.md:{n}" for n in d["checked_in_open"]))
    for month, nums in sorted(d["archive_due"].items()):
        lines.append(f"archive due: {len(nums)} done items from {month} → archive/todo/{month}.md "
                     f"(todo.md:{nums[0]}–{nums[-1]})")
    return "\n".join(lines)


# --- who ----------------------------------------------------------------------------------------


def cmd_who(root: Path, terms: List[str], top: int = 10) -> Dict[str, object]:
    pages = all_pages(root)
    people = {p.slug: p for p in pages if p.folder == "people"}
    wanted = {t.strip().lower() for t in terms if t.strip()}
    matched = [p for p in pages if p.folder in bl.MENTION_FOLDERS
               and any(n.lower() in wanted for n, _ in bl.page_names(p))]
    expanded: List[str] = []
    for t in list(terms) + [n for p in matched for n, _ in bl.page_names(p) if n != p.slug]:
        if t.strip() and t.strip().lower() not in {e.lower() for e in expanded}:
            expanded.append(t.strip())
    matched_keys = {p.key for p in matched}

    days: Dict[str, set] = {}
    stake: Dict[str, int] = {}
    last: Dict[str, str] = {}
    sources: Dict[str, List[str]] = {}

    def note(slug, when=None, src=None):
        if when and when > last.get(slug, ""):
            last[slug] = when
        if src and src not in sources.setdefault(slug, []):
            sources[slug].append(src)

    if expanded:
        term_re = re.compile(r"(?<!\w)(?:" + "|".join(
            re.escape(t) for t in sorted(expanded, key=len, reverse=True)) + r")(?!\w)", re.I)
        for day, path in reversed(bl.daily_notes(root)):
            for b in bl.blocks(bl.read(path), day):
                hay = b.context + "\n" + b.text
                if not (term_re.search(hay) or bl.link_keys(hay) & matched_keys):
                    continue
                for key in b.link_keys:
                    if key.startswith("people/"):
                        slug = key[len("people/"):]
                        days.setdefault(slug, set()).add(day)
                        note(slug, day, f"[[daily/{day}]]")
    tables = bl.mention_tables(root) if matched else {}
    for p in matched:
        for slug in tables.get(p.key, {}):
            note(slug, None, f"[[{p.key}]]")  # the page is a better first source than a daily note
        for _, line in bl.find_section(p.text, "Stakeholders"):
            for slug in {s for f, s, _ in bl.links(line) if f == "people"}:
                stake[slug] = stake.get(slug, 0) + 1
                note(slug, None, f"[[{p.key}]]")

    ranked = []
    for slug in set(days) | set(stake):
        page = people.get(slug)
        role = bl.field_line(page.text, "Role") if page else None
        srcs = sources.get(slug, [])
        pages_first = [s for s in srcs if not s.startswith("[[daily/")] + [s for s in srcs if s.startswith("[[daily/")]
        ranked.append({
            "slug": slug, "link": page.link() if page else f"[[people/{slug}]]",
            "score": len(days.get(slug, ())) + stake.get(slug, 0),
            "days": len(days.get(slug, ())), "stakeholder": stake.get(slug, 0),
            "last": last.get(slug), "role": clip(bl.mask_phi(role), False, 110) if role else None,
            "has_page": page is not None, "sources": pages_first[:3],
        })
    ranked.sort(key=lambda r: r["slug"])
    ranked.sort(key=lambda r: r["last"] or "", reverse=True)
    ranked.sort(key=lambda r: r["score"], reverse=True)  # stable: score, then last date, then slug
    near = []
    if not ranked:
        names = {n.lower(): p for p in pages if p.folder in ("topics", "projects") for n, _ in bl.page_names(p)}
        for t in wanted:
            for c in difflib.get_close_matches(t, list(names), n=5, cutoff=0.6):
                if names[c].link() not in near:
                    near.append(names[c].link())
    return {"terms": list(terms), "expanded": expanded, "matched_pages": sorted(matched_keys),
            "people": ranked[:top], "total": len(ranked), "near": near[:5]}


def render_who(d: Dict[str, object]) -> str:
    lines = [f'# who: {", ".join(d["terms"])}', "terms: " + ", ".join(d["expanded"])]
    if d["matched_pages"]:
        lines.append("pages: " + ", ".join(f"[[{k}]]" for k in d["matched_pages"]))
    if not d["people"]:
        lines.append("no people matched" + (f'; nearest pages: {", ".join(d["near"])}' if d["near"] else ""))
    for n, r in enumerate(d["people"], 1):
        parts = [f'{k} {r[k]}' for k in ("days", "stakeholder") if r[k]]
        role = r["role"] or ("unknown" if r["has_page"] else "no people page")
        lines.append(f'{n}. {r["link"]} — score {r["score"]} ({", ".join(parts)}), last {r["last"] or "?"}'
                     f' — Role: {role} — sources: {", ".join(r["sources"])}')
    if d["total"] > len(d["people"]):
        lines.append(f'({d["total"] - len(d["people"])} more; use --top)')
    return "\n".join(lines)


# --- prs ----------------------------------------------------------------------------------------
# The owner's GitHub PRs, read through the `gh` CLI (whoever `gh` is logged in as; read-only API calls only).
# Prints states, people and timestamps, never PR bodies or comment text.

PR_SYNC_RE = re.compile(r"\*\*PR sync\*\* \(through (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z)\)")
PR_SYNC_DEFAULT_DAYS = 7
PR_MAX_REFS = 6
# Search qualifiers, one aliased search each in a single GraphQL call (the search API's secondary rate
# limit trips on several back-to-back REST searches): the role the owner has on the PR. `{me}` is their login,
# `{since}` the sync date. Review requests count only when made to them by name; team (CODEOWNERS)
# requests are skipped.
PR_ROLES = {
    "author": "is:pr author:{me} updated:>={since}",
    "review-requested": "is:pr is:open user-review-requested:{me}",
    "assignee": "is:pr is:open assignee:{me}",
    "reviewed": "is:pr reviewed-by:{me} updated:>={since}",
}
PR_NODE = """... on PullRequest { number title url state isDraft reviewDecision mergedAt closedAt updatedAt
  author { login } repository { nameWithOwner }
  reviewRequests(first: 20) { nodes { requestedReviewer { ... on User { login } ... on Team { name } } } }
  assignees(first: 10) { nodes { login } }
  reviews(last: 50) { nodes { author { login } state submittedAt } }
  comments(last: 50) { nodes { author { login } createdAt } }
  commits(last: 30) { nodes { commit { committedDate statusCheckRollup { state } } } } }"""


# `prs --open`: a snapshot of every open PR the owner is involved in, whatever the sync marker says.
# "commented" covers both conversation comments and reviews, so a PR they left comments on stays listed
# while it's open.
PR_OPEN_ROLES = {
    "author": "is:pr is:open author:{me}",
    "review-requested": "is:pr is:open user-review-requested:{me}",
    "assignee": "is:pr is:open assignee:{me}",
    "commented": "is:pr is:open commenter:{me}",
    "reviewed": "is:pr is:open reviewed-by:{me}",
}
PR_THREADS = " reviewThreads(first: 100) { nodes { isResolved comments(first: 1) { nodes { author { login } } } } }"


def pr_query(me: str, since_day: str, roles: Optional[Dict[str, str]] = None, node: str = PR_NODE) -> str:
    parts = [f'{role.replace("-", "_")}: search(type: ISSUE, first: 50, query: {json.dumps(q.format(me=me, since=since_day))}) '
             f"{{ nodes {{ {node} }} }}" for role, q in (roles or PR_ROLES).items()]
    return "query { " + " ".join(parts) + " }"


def normalize_pr(n: Dict) -> Dict:
    """A GraphQL PR node in the flat shape summarize_pr reads."""
    commits = [c["commit"] for c in (n.get("commits") or {}).get("nodes") or []]
    rollup = (commits[-1].get("statusCheckRollup") or {}).get("state") if commits else None
    return {
        "number": n["number"], "title": n["title"], "url": n["url"], "state": n["state"],
        "isDraft": n.get("isDraft"), "reviewDecision": n.get("reviewDecision"),
        "mergedAt": n.get("mergedAt"), "closedAt": n.get("closedAt"), "updatedAt": n.get("updatedAt"),
        "author": n.get("author") or {"login": "ghost"},
        "repo": (n.get("repository") or {}).get("nameWithOwner", ""),
        "reviewRequests": [r.get("requestedReviewer") or {} for r in (n.get("reviewRequests") or {}).get("nodes") or []],
        "reviews": [dict(r, author=r.get("author") or {"login": "ghost"}) for r in (n.get("reviews") or {}).get("nodes") or []],
        "comments": [dict(c, author=c.get("author") or {"login": "ghost"}) for c in (n.get("comments") or {}).get("nodes") or []],
        "commits": commits,
        "statusCheckRollup": [{"state": rollup}] if rollup else [],
        "threads": [{"resolved": bool(t.get("isResolved")),
                     "by": (((t.get("comments") or {}).get("nodes") or [{}])[0].get("author") or {}).get("login", "ghost")}
                    for t in (n.get("reviewThreads") or {}).get("nodes") or []],
    }
BOT_RE = re.compile(r"\[bot\]$|^(github-actions|linear|claude|copilot|svc-)", re.I)
def gh_login_suffix(root: Path) -> str:
    """Enterprise-managed GitHub accounts are often <email user>_<suffix> (github.login_suffix)."""
    g = config(root).get("github")
    s = g.get("login_suffix") if isinstance(g, dict) else None
    return s.strip() if isinstance(s, str) else ""


def pr_sync_on(root: Path) -> bool:
    """PR sync can be turned off in brain.config.json ("github": {"pr_sync": false})."""
    g = config(root).get("github")
    return not (isinstance(g, dict) and g.get("pr_sync") is False)


def gh_json(args: List[str]):
    """Run `gh <args>` and parse its JSON. Raises RuntimeError with gh's message on failure."""
    import subprocess
    p = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout).strip() or f"gh exited {p.returncode}")
    return json.loads(p.stdout or "null")


def last_pr_sync(root: Path) -> Optional[str]:
    """The newest `**PR sync** (through <UTC time>)` marker in the daily notes, or None."""
    for _, path in reversed(bl.daily_notes(root)):
        hits = PR_SYNC_RE.findall(bl.read(path))
        if hits:
            return max(hits)
    return None


def login_people(root: Path) -> Dict[str, Dict[str, str]]:
    """{GitHub login: {"name", "link"}} via the directory email's user part, plus the configured
    login suffix if any (jdoe1 → jdoe1, or jdoe1_acme with "login_suffix": "_acme")."""
    people = {p.slug: p for p in all_pages(root, ["person"])}
    suffix = gh_login_suffix(root)
    out: Dict[str, Dict[str, str]] = {}
    for r in load_directory(root):
        user = r["email"].split("@")[0]
        if not user:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", r["name"].lower()).strip("-")
        page = people.get(slug)
        who = {"name": r["name"], "link": page.link() if page else ""}
        out[user.lower()] = who
        if suffix:
            out[(user + suffix).lower()] = who
    return out


def vault_refs(root: Path, repo: str, number: int, title: str) -> List[str]:
    """`file:line` of todo.md and page lines that mention this PR (URL, repo#N, PR #N or its ticket ID)."""
    name = repo.split("/")[-1]
    pats = [rf"{re.escape(repo)}/pull/{number}\b", rf"{re.escape(name)}#{number}\b", rf"\bPR #{number}\b"]
    if number >= 1000:  # a bare "#14543" is specific enough; a bare "#4" isn't
        pats.append(rf"(?<![\w/])#{number}\b")
    ticket = re.search(r"\b([A-Z][A-Z0-9]+-\d+)\b", title)
    if ticket:
        pats.append(rf"\b{re.escape(ticket.group(1))}\b(?!\d)")
    rx = re.compile("|".join(pats))
    files = [root / "todo.md"] + [p.path for p in all_pages(root)]
    refs = []
    for f in files:
        if not f.is_file():
            continue
        in_done = False
        for n, line in enumerate(bl.read(f).split("\n"), 1):
            if f.name == "todo.md" and line.startswith("## "):
                in_done = line.strip() == "## Done"
            if not in_done and rx.search(line):  # done todos are history; skip them
                refs.append(f"{f.relative_to(root).as_posix()}:{n}")
    return refs[:PR_MAX_REFS] + ([f"+{len(refs) - PR_MAX_REFS} more"] if len(refs) > PR_MAX_REFS else [])


def _who(login: str, people: Dict[str, Dict[str, str]], me: str = "") -> str:
    if me and login.lower() == me.lower():
        return "me"
    p = people.get(login.lower())
    return (p["link"] or p["name"]) if p else login


def summarize_pr(pr: Dict, roles: List[str], me: str, since: str,
                 people: Dict[str, Dict[str, str]], refs: List[str]) -> Dict[str, object]:
    """One PR's state and what happened after `since` (an ISO UTC time), with a suggested action."""
    state = "draft" if pr.get("isDraft") and pr["state"] == "OPEN" else pr["state"].lower()
    reviews = [r for r in pr.get("reviews") or [] if not BOT_RE.search(r["author"]["login"])]
    comments = [c for c in pr.get("comments") or [] if not BOT_RE.search(c["author"]["login"])]
    commits = [c.get("committedDate") or "" for c in pr.get("commits") or []]
    last_push = max(commits) if commits else ""
    events = []
    for r in reviews:
        if r["submittedAt"] > since and r["author"]["login"] != me:
            events.append({"at": r["submittedAt"], "who": _who(r["author"]["login"], people),
                           "what": r["state"].lower().replace("_", " ")})
    for c in comments:
        if c["createdAt"] > since and c["author"]["login"] != me:
            events.append({"at": c["createdAt"], "who": _who(c["author"]["login"], people), "what": "commented"})
    for key, what in (("mergedAt", "merged"), ("closedAt", "closed")):
        if pr.get(key) and pr[key] > since and not (what == "closed" and pr.get("mergedAt")):
            events.append({"at": pr[key], "who": "", "what": what})
    pushes_since = [c for c in commits if c > since]
    if pushes_since and "author" not in roles:
        events.append({"at": max(pushes_since), "who": _who(pr["author"]["login"], people),
                       "what": f"pushed {len(pushes_since)} commit{'s' if len(pushes_since) > 1 else ''}"})
    events.sort(key=lambda e: e["at"])
    checks = [(c.get("conclusion") or c.get("state") or "").upper() for c in pr.get("statusCheckRollup") or []]
    failing = sum(1 for c in checks if c in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED"))
    requested = [(r.get("login") or r.get("name") or "") for r in pr.get("reviewRequests") or []]
    my_last_review = max((r["submittedAt"] for r in reviews if r["author"]["login"] == me), default="")

    if state in ("merged", "closed"):
        action = f"{state}: close or update its todo, threads and project lines"
    elif "author" in roles:
        if pr.get("reviewDecision") == "APPROVED":
            action = "approved: land it" + (" (checks failing)" if failing else "")
        elif pr.get("reviewDecision") == "CHANGES_REQUESTED":
            action = "changes requested: address the review"
        elif any(e["what"] in ("commented", "changes requested") for e in events):
            action = "new comments: reply"
        elif state == "draft":
            action = "draft: finish and mark ready"
        else:
            action = "waiting on review"
    elif me in requested or "review-requested" in roles:
        action = "review requested: review it" if not my_last_review else (
            "re-review: new commits since my last review" if last_push > my_last_review else "review requested again")
    elif "reviewed" in roles and last_push > my_last_review:
        action = "re-review: new commits since my last review"
    elif "reviewed" in roles and any(
            e["what"] == "commented" and e["at"] > my_last_review and e["who"] == _who(pr["author"]["login"], people)
            for e in events):
        action = "author replied to my review: read and respond"
    else:
        action = "no action"
    return {
        "repo": pr["url"].split("/pull/")[0].split("github.com/")[-1], "number": pr["number"],
        "title": pr["title"], "url": pr["url"], "state": state, "roles": roles,
        "author": _who(pr["author"]["login"], people), "review_decision": pr.get("reviewDecision") or "",
        "requested": [_who(r, people, me) for r in requested], "failing_checks": failing,
        "events": events, "action": action, "refs": refs,
    }


def cmd_prs(root: Path, since: Optional[str] = None, now: Optional[str] = None,
            fetch=None) -> Dict[str, object]:
    """PRs the owner authored, reviews, is assigned or asked to review, updated since the last PR sync."""
    from datetime import datetime, timezone
    fetch = fetch or gh_json
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    auto = last_pr_sync(root)
    since = since or auto or (
        (date.fromisoformat(now[:10]) - timedelta(days=PR_SYNC_DEFAULT_DAYS)).isoformat() + "T00:00Z")
    out: Dict[str, object] = {"since": since, "since_source": "marker" if auto and since == auto else (
        "argument" if auto != since and since else "default"), "now": now, "prs": [], "errors": []}
    if not pr_sync_on(root):
        out["off"] = True
        return out
    try:
        me = fetch(["api", "user"])["login"]
    except Exception as e:  # gh missing, not logged in, offline
        out["errors"].append(f"gh: {e}")
        return out
    try:
        data = fetch(["api", "graphql", "-f", "query=" + pr_query(me, since[:10])])
    except Exception as e:
        out["errors"].append(f"search: {e}")
        return out
    found: Dict[str, Dict[str, object]] = {}
    for role in PR_ROLES:
        for n in ((data or {}).get("data") or {}).get(role.replace("-", "_"), {}).get("nodes") or []:
            if not n.get("url"):
                continue
            entry = found.setdefault(n["url"], {"pr": normalize_pr(n), "roles": []})
            if role not in entry["roles"]:
                entry["roles"].append(role)
    people = login_people(root)
    for url, f in sorted(found.items(), key=lambda kv: (kv[1]["pr"]["repo"], kv[1]["pr"]["number"])):
        pr = f["pr"]
        refs = vault_refs(root, pr["repo"], pr["number"], pr["title"])
        s = summarize_pr(pr, f["roles"], me, since, people, refs)
        if s["events"] or s["action"].startswith(("review requested", "re-review", "approved", "changes")) \
                or (s["state"] in ("open", "draft") and "author" in s["roles"]):
            out["prs"].append(s)
    return out


def overview_pr(pr: Dict, roles: List[str], me: str, people: Dict[str, Dict[str, str]],
                refs: List[str], today: date) -> Dict[str, object]:
    """One open PR's current state and what it's waiting on (no sync window)."""
    state = "draft" if pr.get("isDraft") else "open"
    mine = "author" in roles
    reviews = [r for r in pr.get("reviews") or [] if not BOT_RE.search(r["author"]["login"])]
    my_last_review = max((r["submittedAt"] for r in reviews if r["author"]["login"] == me), default="")
    commits = [c.get("committedDate") or "" for c in pr.get("commits") or []]
    last_push = max(commits) if commits else ""
    requested = [(r.get("login") or r.get("name") or "") for r in pr.get("reviewRequests") or []]
    checks = [(c.get("conclusion") or c.get("state") or "").upper() for c in pr.get("statusCheckRollup") or []]
    failing = sum(1 for c in checks if c in ("FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED"))
    open_threads = [t for t in pr.get("threads") or [] if not t["resolved"] and not BOT_RE.search(t["by"])]
    mine_threads = sum(1 for t in open_threads if t["by"] == me)
    decision = pr.get("reviewDecision") or ""
    others = [_who(r, people, me) for r in requested if r != me]
    if mine:
        if re.search(r"\b(do not|don't|dont) merge\b|\bDNM\b", pr["title"], re.I):
            action = "parked on purpose (do not merge): no action"
        elif state == "draft":
            action = "draft: finish and mark ready"
        elif decision == "APPROVED":
            action = "approved: land it"
        elif decision == "CHANGES_REQUESTED":
            action = "changes requested: address the review"
        elif len(open_threads) > mine_threads:
            action = "unresolved review threads: reply or fix"
        else:
            action = "waiting on review" + (f" from {', '.join(others)}" if others else " (no reviewer requested)")
    elif me in requested:
        action = "review requested: review it" if not my_last_review else "re-review requested"
    elif my_last_review and last_push > my_last_review:
        action = "new commits since my last review: re-review"
    elif mine_threads:
        action = "my review threads still unresolved: check the replies"
    elif "assignee" in roles:
        action = "assigned to me"
    else:
        action = "no action (I commented or reviewed; waiting on the author)"
    updated = (pr.get("updatedAt") or "")[:10]
    age = (today - date.fromisoformat(updated)).days if updated else None
    return {
        "repo": pr["repo"], "number": pr["number"], "title": pr["title"], "url": pr["url"],
        "state": state, "roles": roles, "author": _who(pr["author"]["login"], people, me),
        "review_decision": decision.lower().replace("_", " "), "waiting_on": others,
        "failing_checks": failing, "unresolved_threads": len(open_threads), "my_unresolved_threads": mine_threads,
        "updated": updated, "idle_days": age, "action": action, "refs": refs,
    }


def cmd_prs_open(root: Path, today: Optional[date] = None, fetch=None) -> Dict[str, object]:
    """Every open PR the owner authored, is asked to review by name, is assigned to, or commented on/reviewed."""
    fetch = fetch or gh_json
    today = today or date.today()
    out: Dict[str, object] = {"date": today.isoformat(), "prs": [], "errors": []}
    if not pr_sync_on(root):
        out["off"] = True
        return out
    try:
        me = fetch(["api", "user"])["login"]
        data = fetch(["api", "graphql", "-f", "query=" + pr_query(me, "", PR_OPEN_ROLES, PR_NODE[:-1] + PR_THREADS + " }")])
    except Exception as e:  # gh missing, not logged in, offline, rate limit
        out["errors"].append(f"gh: {e}")
        return out
    found: Dict[str, Dict[str, object]] = {}
    for role in PR_OPEN_ROLES:
        for n in ((data or {}).get("data") or {}).get(role.replace("-", "_"), {}).get("nodes") or []:
            if n.get("url") and n.get("state") == "OPEN":
                entry = found.setdefault(n["url"], {"pr": normalize_pr(n), "roles": []})
                if role not in entry["roles"]:
                    entry["roles"].append(role)
    people = login_people(root)
    for _, f in sorted(found.items(), key=lambda kv: (kv[1]["pr"]["repo"], kv[1]["pr"]["number"])):
        pr = f["pr"]
        out["prs"].append(overview_pr(pr, f["roles"], me, people,
                                      vault_refs(root, pr["repo"], pr["number"], pr["title"]), today))
    return out


PR_SYNC_OFF = "PR sync is off (github.pr_sync is false in brain.config.json). Skip the PR steps."


def render_prs_open(d: Dict[str, object]) -> str:
    if d.get("off"):
        return PR_SYNC_OFF
    lines = [f'# open PRs as of {d["date"]} (snapshot; not a sync, writes no marker)']
    lines += [f"⚠️ {e}" for e in d["errors"]]
    groups = [("Mine (open or draft)", lambda p: "author" in p["roles"]),
              ("Asked to review / assigned", lambda p: "author" not in p["roles"]
               and ("review-requested" in p["roles"] or "assignee" in p["roles"]
                    or p["action"].startswith("review requested"))),
              ("Commented on / reviewed, still open", lambda p: "author" not in p["roles"]
               and not ("review-requested" in p["roles"] or "assignee" in p["roles"]
                        or p["action"].startswith("review requested")))]
    for title, keep in groups:
        prs = [p for p in d["prs"] if keep(p)]
        lines.append(f"## {title} ({len(prs)})")
        for p in prs:
            name = f'{p["repo"].split("/")[-1]}#{p["number"]}'
            extra = [p["state"]] + ([p["review_decision"]] if p["review_decision"] else [])
            if "author" not in p["roles"]:
                extra.append(f'by {p["author"]}')
            if p["unresolved_threads"]:
                extra.append(f'{p["unresolved_threads"]} unresolved thread{"s" if p["unresolved_threads"] > 1 else ""}'
                             + (f' ({p["my_unresolved_threads"]} mine)' if p["my_unresolved_threads"] else ""))
            if p["failing_checks"]:
                extra.append("checks failing")
            if p["idle_days"] is not None:
                extra.append(f'updated {p["updated"]} ({p["idle_days"]}d)')
            lines.append(f'- [{name}]({p["url"]}) {p["title"]} — {", ".join(extra)} — **{p["action"]}**')
            lines.append(f'  - in the vault: {", ".join(p["refs"]) if p["refs"] else "nowhere yet"}')
    return "\n".join(lines)


def render_prs(d: Dict[str, object]) -> str:
    if d.get("off"):
        return PR_SYNC_OFF
    lines = [f'# prs since {d["since"]} ({d["since_source"]}) — now {d["now"]}',
             "Write the next marker as: **PR sync** (through " + d["now"] + ")"]
    lines += [f"⚠️ {e}" for e in d["errors"]]
    groups = [("Authored", lambda p: "author" in p["roles"]),
              ("Reviewing / assigned", lambda p: "author" not in p["roles"])]
    for title, keep in groups:
        prs = [p for p in d["prs"] if keep(p)]
        lines.append(f"## {title} ({len(prs)})")
        for p in prs:
            name = f'{p["repo"].split("/")[-1]}#{p["number"]}'
            extra = [p["state"]] + ([p["review_decision"].lower().replace("_", " ")] if p["review_decision"] else [])
            if "author" not in p["roles"]:
                extra.append(f'by {p["author"]}')
            lines.append(f'- [{name}]({p["url"]}) {p["title"]} — {", ".join(extra)} — **{p["action"]}**')
            for e in p["events"]:
                lines.append(f'  - {e["at"][:16].replace("T", " ")}Z {e["who"]} {e["what"]}'.replace("Z  ", "Z "))
            if p["requested"]:
                lines.append(f'  - waiting on: {", ".join(p["requested"])}')
            lines.append(f'  - in the vault: {", ".join(p["refs"]) if p["refs"] else "nowhere yet"}')
    return "\n".join(lines)


# --- main ---------------------------------------------------------------------------------------


def iso_date(s: str) -> date:
    d = bl.parse_date(s)
    if not d:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {s}")
    return d


def main(argv: Optional[List[str]] = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print JSON instead of markdown")
    common.add_argument("--root", type=Path, default=bl.ROOT, help=argparse.SUPPRESS)
    ap = argparse.ArgumentParser(prog="brain.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("today", parents=[common], help="ranked todos and open threads")
    p.add_argument("--date", type=iso_date, default=date.today())
    p.add_argument("--full", action="store_true", help="don't shorten long lines")
    p = sub.add_parser("who", parents=[common], help="who knows about a topic")
    p.add_argument("terms", nargs="+", help="quote multi-word terms")
    p.add_argument("--top", type=int, default=10)
    p = sub.add_parser("context", parents=[common], help="a page's key facts and where to edit")
    p.add_argument("name")
    p.add_argument("--log", type=int, default=5, help="daily-note mentions to show")
    p.add_argument("--full", action="store_true", help="don't shorten long lines")
    p = sub.add_parser("history", parents=[common], help="a page's history, from the daily notes")
    p.add_argument("name")
    p.add_argument("--limit", type=int, default=30, help="newest N entries; 0 for all")
    p.add_argument("--since", type=iso_date)
    p.add_argument("--archived", action="store_true", help="also show the frozen page logs in archive/logs/")
    p.add_argument("--full", action="store_true", help="don't shorten long lines")
    p = sub.add_parser("resolve", parents=[common], help="match names to pages")
    p.add_argument("names", nargs="+")
    p.add_argument("--type", action="append", choices=sorted(bl.FOLDERS.values()))
    p = sub.add_parser("prs", parents=[common], help="my GitHub PRs' changes since the last PR sync (via gh)")
    p.add_argument("--since", help="ISO date or UTC time (default: the last PR sync marker, else 7 days)")
    p.add_argument("--open", action="store_true",
                   help="snapshot of every open PR I'm involved in (ignores --since; for /today)")
    p = sub.add_parser("directory", parents=[common], help="look names up in your org's directory export (optional)")
    p.add_argument("names", nargs="+", help="quote full names")
    p.add_argument("--limit", type=int, default=8)
    a = ap.parse_args(argv)
    root = a.root.resolve()

    if a.cmd == "today":
        data, render = cmd_today(root, a.date, a.full), render_today
    elif a.cmd == "who":
        data, render = cmd_who(root, a.terms, a.top), render_who
    elif a.cmd == "context":
        data, render = cmd_context(root, a.name, a.log, a.full), render_context
    elif a.cmd == "history":
        since = a.since.isoformat() if a.since else None
        data, render = cmd_history(root, a.name, a.limit, since, a.archived, a.full), render_history
    elif a.cmd == "directory":
        data, render = cmd_directory(root, a.names, a.limit), render_directory
    elif a.cmd == "prs" and a.open:
        data, render = cmd_prs_open(root), render_prs_open
    elif a.cmd == "prs":
        since = a.since
        if since and re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
            since += "T00:00Z"
        data, render = cmd_prs(root, since), render_prs
    else:
        data, render = cmd_resolve(root, a.names, a.type), render_resolve
    print(json.dumps(data, indent=1, default=sorted) if a.json else render(data))
    return 1 if a.cmd in ("context", "history") and "key" not in data else 0


if __name__ == "__main__":
    sys.exit(main())
