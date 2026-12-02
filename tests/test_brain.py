"""Tests for the read-only brain CLI (.claude/tools/brain.py, brainlib.py).

Run: .venv/bin/python -m pytest -q
The fixture vault is written to a temp dir (not tests/fixtures/*.md, so Obsidian and
phi-index.md never see fake notes). All names and PHI-looking values are fabricated.
"""
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".claude" / "tools"
sys.path.insert(0, str(TOOLS))

import brain  # noqa: E402
import brainlib as bl  # noqa: E402

PHI_NAME = "Zebulon Quackenbush"
PHI_MRN = "MRN88812345"
DAY = date(2026, 10, 7)  # a Wednesday; week is 2026-10-05..2026-10-11


def span(value, typ):
    return f'<span class="phi" data-phi="{typ}">{value}</span>'


VAULT = {
    "people/sarah-chen.md": """---
type: person
aliases: [Sarah]
---
# Sarah Chen
- **Role:** QA lead
- **Team:** QA
- **How we met:** standup
- **Communication style:** Slack, short

## Open threads
- [ ] I owe: send the rules doc (since 2026-10-01) [[daily/2026-10-01]]
- [ ] They owe me: intro to the payer contact (since 2026-09-21) [[daily/2026-09-21]]
- [x] I owe: old thing (since 2026-09-21) [[daily/2026-09-21]] — done 2026-09-22

## Interaction log
- 2026-10-01 — ED rules sync [[daily/2026-10-01]]
- 2026-10-02 — ED docs again [[daily/2026-10-02]]
- 2026-10-05 — ED follow-up [[daily/2026-10-05]]
""",
    "people/sarah-lee.md": """---
type: person
aliases: [Sarah]
---
# Sarah Lee
- **Role:** unknown

## Open threads

## Interaction log
- 2026-10-02 — lunch [[daily/2026-10-02]]
""",
    "people/mike-jones.md": f"""---
type: person
aliases: [Mike, Michael]
---
# Mike Jones
- **Role:** Billing engineer

## Open threads
- [ ] Discuss: the denied claim for {span(PHI_NAME, "name")} (since 2026-10-06) [[daily/2026-10-06]]

## Interaction log
- 2026-09-21 — kickoff [[daily/2026-09-21]]
""",
    "projects/ed-rules.md": """---
type: project
aliases: [ED rules, emergency rules]
status: active
---
# ED rules engine
## Goal
## Stakeholders
- [[people/sarah-chen|Sarah Chen]]: owns QA
- [[people/mike-jones|Mike Jones]] and [[people/mike-jones|Mike]] (same line, counted once)
## Decisions
## Open questions
- ~~Who owns it?~~ Sarah.
- ~~Which payer?~~ Resolved. *Still open:* which modifier wins?
- How do we test it?
## Links
## Log
- 2026-10-01 — kickoff [[daily/2026-10-01]]
- 2026-10-05 — follow-up [[daily/2026-10-05]]
""",
    "projects/billing-migration.md": """---
type: project
aliases: []
status: paused
---
# Billing migration
## Stakeholders
- [[people/mike-jones|Mike Jones]]
## Log
- 2026-09-21 — kickoff [[daily/2026-09-21]]
""",
    "topics/emergency-documentation.md": """---
type: topic
aliases: [ED, emergency department]
---
# Emergency documentation
## Summary
## People who know
| Person | Mentions | Last |
|---|---|---|
| [[people/sarah-chen\\|Sarah Chen]] | 3 | 2026-10-05 |
| [[people/mike-jones|Mike Jones]] | 1 | 2026-10-01 |
## Interaction log
- 2026-10-01 — sync [[daily/2026-10-01]]
""",
    "dev-tools/pghero.md": """---
type: tool
aliases: [PgHero, pg hero]
status: in use
---
# PgHero
## What it is
A Postgres performance dashboard.
""",
    "topics/modifiers.md": """---
type: topic
aliases:
  - modifier
  - modifiers
---
# Modifiers
## People who know
| Person | Mentions | Last |
|---|---|---|
## Interaction log
""",
    "daily/2026-09-21.md": """---
date: 2026-09-21
type: daily
---
# 2026-09-21
## Meetings
- Kickoff for [[projects/billing-migration]] with [[people/mike-jones|Mike Jones]]
""",
    "daily/2026-10-01.md": """---
date: 2026-10-01
type: daily
---
# 2026-10-01
## Meetings
- ED rules sync with [[people/sarah-chen|Sarah Chen]] ([[topics/emergency-documentation]])
  - [[people/mike-jones|Mike Jones]] raised a triage edge case
- Unrelated chat with [[people/sarah-lee|Sarah Lee]]
""",
    "daily/2026-10-02.md": """---
date: 2026-10-02
type: daily
---
# 2026-10-02
## Summary
Talked to [[people/sarah-chen|Sarah]] about ED docs again.

Lunch with [[people/sarah-lee|Sarah Lee]].
""",
    "daily/2026-10-05.md": """---
date: 2026-10-05
type: daily
---
# 2026-10-05
## Notes
- [[people/sarah-chen|Sarah]] ED follow-up
- [[people/sarah-chen|Sarah]] another emergency department point, same day
### Emergency department
- [[people/sarah-lee|Sarah Lee]] shared a checklist
""",
    "daily/2026-10-06.md": f"""---
date: 2026-10-06
type: daily
phi: true
tags: [phi]
---
# 2026-10-06
## Notes
- Reviewed a denied claim for {span(PHI_NAME, "name")} ({span(PHI_MRN, "mrn")}) with [[people/mike-jones|Mike Jones]]; modifier missing
""",
    "daily/2026-10-07.md": """---
date: 2026-10-07
type: daily
---
# 2026-10-07
## Summary
Planning day.
""",
    "archive/logs/2026-09.md": """---
type: archive
---
# Archived page logs, 2026-09
## [[people/mike-jones|Mike Jones]]
- 2026-09-21 — kickoff (archived) [[daily/2026-09-21]]
## [[people/sarah-chen|Sarah Chen]]
- 2026-09-30 — not Mike's [[daily/2026-09-30]]
""",
    "todo.md": f"""# To-do

## Open
- [ ] Book a room — me — 2026-10-09 — P3 — [[daily/2026-10-06]]
- [ ] Draft the [[projects/billing-migration]] plan — me — none — P3 — [[daily/2026-09-21]]
- [ ] Send rules doc to [[people/sarah-chen|Sarah Chen]] — me — 2026-10-05 — P2 — [[daily/2026-10-01]]
- [ ] Ask [[people/mike-jones|Mike Jones]] about access — [[people/mike-jones|Mike Jones]] — none — P3 — [[daily/2026-09-21]]
- [ ] Fix the modifier bug — note — with a dash — me — none — P1 — [[daily/2026-10-06]]
- [ ] Read [[topics/modifiers]] notes — me — none — P2 — [[daily/2026-10-02]]
- [ ] Review the [[projects/ed-rules|ED rules]] PR — me — 2026-10-07 — P3 — [[daily/2026-10-05]]
- [ ] Call the vendor back — tomorrow — P1
- [ ] Check the claim for {span(PHI_NAME, "name")} — me — none — P3 — [[daily/2026-10-06]]

## Done
- [x] Set up laptop — me — 2026-09-22 — P1 — [[daily/2026-09-21]] — done 2026-09-22
""",
}


@pytest.fixture(scope="module")
def vault(tmp_path_factory):
    root = tmp_path_factory.mktemp("vault")
    for rel, text in VAULT.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return root


def run(root, *args):
    """(markdown, parsed JSON) for one command."""
    md = subprocess.run([sys.executable, str(TOOLS / "brain.py"), *args, "--root", str(root)],
                        capture_output=True, text=True)
    js = subprocess.run([sys.executable, str(TOOLS / "brain.py"), *args, "--root", str(root), "--json"],
                        capture_output=True, text=True)
    assert md.stderr == "" and js.stderr == "", md.stderr + js.stderr
    return md.stdout, json.loads(js.stdout)


# --- brainlib ---------------------------------------------------------------------------------


def test_mask_phi():
    text = f"a {span(PHI_NAME, 'name')} b {span(PHI_MRN, 'mrn')} c"
    assert bl.mask_phi(text) == "a [PHI:name] b [PHI:mrn] c"
    assert bl.mask_phi('x <span class="phi">Bare</span> y') == "x [PHI:?] y"
    assert "Broken" not in bl.mask_phi('x <span class="phi" data-phi="name">Broken\nvalue</span>')


def test_frontmatter_inline_and_block_lists():
    assert bl.frontmatter(VAULT["people/mike-jones.md"])["aliases"] == ["Mike", "Michael"]
    assert bl.frontmatter(VAULT["topics/modifiers.md"])["aliases"] == ["modifier", "modifiers"]
    fm = bl.frontmatter(VAULT["projects/billing-migration.md"])
    assert fm["aliases"] == [] and fm["status"] == "paused" and fm["type"] == "project"
    assert bl.frontmatter("no frontmatter") == {"type": None, "aliases": [], "status": None}


def test_sections():
    secs = bl.sections(VAULT["projects/ed-rules.md"])
    assert list(secs)[:3] == ["", "Goal", "Stakeholders"]
    assert secs["Log"][0].startswith("- 2026-10-01")


def test_parse_todo_line():
    t = bl.parse_todo_line("- [ ] Fix it — note — with a dash — me — none — P1 — [[daily/2026-10-06]]")
    assert (t["task"], t["owner"], t["due"], t["priority"], t["source_date"]) == \
        ("Fix it — note — with a dash", "me", None, "P1", "2026-10-06")
    d = bl.parse_todo_line("- [x] X — me — 2026-09-22 — P1 — [[daily/2026-09-21]] — done 2026-09-22 (note)")
    assert d["checked"] and d["done"] == "2026-09-22" and d["due"] == "2026-09-22"
    for bad in ["- [ ] Call the vendor back — tomorrow — P1",
                "- [ ] Task — me — Friday — P2 — [[daily/2026-10-01]]",
                "- [ ] Task — someone — none — P2 — [[daily/2026-10-01]]",
                "- [ ] Task — me — none — P2",
                "- [ ] Task — me — none — P2 — [[daily/2026-10-01]] — whatever",
                "just a line"]:
        assert bl.parse_todo_line(bad)["unparsed"], bad


def test_thread_classification():
    threads = bl.parse_threads(VAULT["people/sarah-chen.md"])
    assert [(t["kind"], t["since"]) for t in threads] == [("owe", "2026-10-01"), ("owed", "2026-09-21")]
    assert [t["kind"] for t in bl.parse_threads(VAULT["people/mike-jones.md"])] == ["other"]
    assert bl.parse_threads(VAULT["people/sarah-lee.md"]) == []


def test_people_table_both_link_formats():
    rows = bl.parse_people_table(VAULT["topics/emergency-documentation.md"])
    assert [(r["slug"], r["label"], r["mentions"], r["last"]) for r in rows] == [
        ("sarah-chen", "Sarah Chen", 3, "2026-10-05"),
        ("mike-jones", "Mike Jones", 1, "2026-10-01"),
    ]


def test_links():
    assert bl.links("[[people/a-b\\|A B]] [[daily/2026-10-01]] [[topics/x#Sec|X]] [[plain]]") == [
        ("people", "a-b", "A B"), ("daily", "2026-10-01", None), ("topics", "x", "X"), ("", "plain", None)]


def test_blocks():
    bs = bl.blocks(VAULT["daily/2026-10-01.md"], "2026-10-01")
    assert [(b.section, b.link_keys) for b in bs] == [
        ("Meetings", {"people/sarah-chen", "topics/emergency-documentation"}),
        ("Meetings", {"people/mike-jones"}),
        ("Meetings", {"people/sarah-lee"}),
    ]
    assert "ED rules sync" in bs[1].context and "ED rules" not in bs[2].context
    paras = bl.blocks(VAULT["daily/2026-10-02.md"], "2026-10-02")
    assert len(paras) == 2 and all(b.section == "Summary" and b.date == "2026-10-02" for b in paras)
    sub = bl.blocks(VAULT["daily/2026-10-05.md"], "2026-10-05")[-1]
    assert sub.context.startswith("Emergency department")


def test_open_question():
    lines = [line for line in bl.sections(VAULT["projects/ed-rules.md"])["Open questions"] if line]
    assert [bl.open_question(line) for line in lines] == [
        None, "- Resolved. *Still open:* which modifier wins?", "- How do we test it?"]


# --- resolve ------------------------------------------------------------------------------------


def test_resolve(vault):
    _, data = run(vault, "resolve", "Mike", "Sarah", "Micheal", "Zed", "ED", "jon", "emergency")
    got = {r["name"]: (r["status"], [c["key"] for c in r["candidates"]]) for r in data["results"]}
    assert got["Mike"] == ("exact", ["people/mike-jones"])
    assert got["Sarah"] == ("ambiguous", ["people/sarah-chen", "people/sarah-lee"])
    assert got["Micheal"] == ("fuzzy", ["people/mike-jones"])
    assert got["Zed"] == ("none", [])
    assert got["ED"] == ("exact", ["topics/emergency-documentation"])
    assert got["jon"] == ("fuzzy", ["people/mike-jones"])  # word prefix of "Mike Jones"
    assert got["emergency"][0] == "ambiguous"


def test_dev_tools_pages(vault, tmp_path):
    # dev-tools/ pages resolve as type "tool" and count toward who / people-who-know like topics.
    _, data = run(vault, "resolve", "pg hero", "--type", "tool")
    r = data["results"][0]
    assert r["status"] == "exact" and r["candidates"][0]["key"] == "dev-tools/pghero"
    extra = tmp_path / "v"
    for rel, text in VAULT.items():
        (extra / rel).parent.mkdir(parents=True, exist_ok=True)
        (extra / rel).write_text(text, encoding="utf-8")
    (extra / "daily/2026-10-20.md").write_text(
        "---\ndate: 2026-10-20\ntype: daily\n---\n# 2026-10-20\n## Notes\n"
        "- Tried [[dev-tools/pghero|PgHero]] on a slow query with [[people/mike-jones|Mike Jones]]\n")
    _, d = run(extra, "who", "PgHero")
    assert d["matched_pages"] == ["dev-tools/pghero"] and d["people"][0]["slug"] == "mike-jones"
    assert bl.mention_tables(extra)["dev-tools/pghero"] == {"mike-jones": {"mentions": 1, "last": "2026-10-20"}}
    sys.path.insert(0, str(ROOT / ".claude" / "hooks"))
    import people_index
    out = people_index.build(extra)
    assert out.index("## Projects") < out.index("## Dev tools") < out.index("### [[dev-tools/pghero|PgHero]]")


def test_resolve_type_filter(vault):
    _, data = run(vault, "resolve", "ED", "--type", "person")
    assert data["results"][0]["status"] == "none"


def test_resolve_slug_beats_alias(vault, tmp_path):
    # "modifiers" is topics/modifiers' slug; another page having it as an alias doesn't make it ambiguous.
    extra = tmp_path / "v"
    for rel, text in VAULT.items():
        (extra / rel).parent.mkdir(parents=True, exist_ok=True)
        (extra / rel).write_text(text, encoding="utf-8")
    (extra / "topics/coding.md").write_text("---\ntype: topic\naliases: [modifiers]\n---\n# Coding\n")
    _, data = run(extra, "resolve", "modifiers")
    r = data["results"][0]
    assert r["status"] == "exact" and r["candidates"][0]["key"] == "topics/modifiers"
    assert [c["key"] for c in r["also"]] == ["topics/coding"]


# --- directory -----------------------------------------------------------------------------------

DIRECTORY = (
    "first_name\tlast_name\ttitle\tlocation\temail\n"
    "Sarah\tChen\tSenior Software Engineer - Platform\tRemote, NY\tSChen4@ACME.EXAMPLE\n"
    "Sarah\tChenoweth\tBilling Rep II\tRemote, TX\tschenoweth@acme.example\n"
    "Kyle\tAdams\tSupport Associate I\tRemote, PA\tkadams@acme.example\n"
    "Kyle\tZhang\tStaff Software Engineer - Platform\tRemote, CA\tkzhang@acme.example\n"
    "David\tRodriguez-Fuentes\tSenior Software Engineer - Platform\tRemote, FL\tdrf@acme.example\n"
    "Aakash\t\tSenior Analyst\tBangalore\talnu1@acme.example\n"
)
CONFIG = '{"directory": {"file": "directory.tsv", "priority_titles": ["Platform"]}}'


@pytest.fixture(scope="module")
def dir_vault(tmp_path_factory):
    root = tmp_path_factory.mktemp("dirvault")
    (root / "directory.tsv").write_text(DIRECTORY, encoding="utf-8")
    (root / "brain.config.json").write_text(CONFIG, encoding="utf-8")
    return root


def test_directory_matching(dir_vault):
    _, d = run(dir_vault, "directory", "sarah chen", "Kyle", "David Rodriguez", "Sara Chen", "Chen",
               "Aakash", "Nobody")
    got = {r["name"]: [(m["name"], m["via"]) for m in r["matches"]] for r in d["results"]}
    assert got["sarah chen"] == [("Sarah Chen", "full")]
    assert got["Kyle"] == [("Kyle Zhang", "first"), ("Kyle Adams", "first")]  # priority_titles first
    assert got["David Rodriguez"] == [("David Rodriguez-Fuentes", "first+last")]
    assert got["Sara Chen"][0] == ("Sarah Chen", "fuzzy")
    assert got["Chen"] == [("Sarah Chen", "last")]
    assert got["Aakash"] == [("Aakash", "full")]
    assert got["Nobody"] == []
    assert d["results"][0]["matches"][0]["email"] == "schen4@acme.example"


def test_directory_without_priority_sorts_by_name(tmp_path):
    (tmp_path / "directory.tsv").write_text(DIRECTORY, encoding="utf-8")
    _, d = run(tmp_path, "directory", "Kyle")
    assert [m["name"] for m in d["results"][0]["matches"]] == ["Kyle Adams", "Kyle Zhang"]


def test_directory_csv_any_column_order(tmp_path):
    (tmp_path / "people.csv").write_text(
        "Email,Full Name,Job Title,Office\n"
        "kzhang@acme.example,Kyle Zhang,Staff Engineer,Remote\n"
        '"lee@acme.example","Ana Lee","Designer, Brand","NYC"\n', encoding="utf-8")
    (tmp_path / "brain.config.json").write_text('{"directory": {"file": "people.csv"}}', encoding="utf-8")
    _, d = run(tmp_path, "directory", "Kyle Zhang", "Ana")
    a, b = d["results"]
    assert (a["matches"][0]["name"], a["matches"][0]["title"]) == ("Kyle Zhang", "Staff Engineer")
    assert b["matches"][0]["title"] == "Designer, Brand" and b["matches"][0]["email"] == "lee@acme.example"


def test_prs_off_in_config(tmp_path):
    (tmp_path / "brain.config.json").write_text('{"github": {"pr_sync": false}}', encoding="utf-8")

    def fetch(args):
        raise AssertionError("gh must not be called when PR sync is off")
    assert brain.cmd_prs(tmp_path, fetch=fetch)["off"] is True
    assert brain.cmd_prs_open(tmp_path, fetch=fetch)["off"] is True
    md, _ = run(tmp_path, "prs")
    assert "PR sync is off" in md


def test_directory_limit_and_missing_file(dir_vault, tmp_path):
    md, d = run(dir_vault, "directory", "Kyle", "--limit", "1")
    assert d["results"][0]["total"] == 2 and len(d["results"][0]["matches"]) == 1
    assert "2 matches (showing 1)" in md
    md, d = run(tmp_path, "directory", "Kyle")
    assert d["loaded"] == 0 and "missing" in md


# --- context -------------------------------------------------------------------------------------


def test_context_person(vault):
    md, data = run(vault, "context", "Mike", "--log", "1")
    assert data["key"] == "people/mike-jones" and data["fields"]["Role"] == "Billing engineer"
    assert data["threads"][0]["kind"] == "other" and "[PHI:name]" in data["threads"][0]["text"]
    assert len(data["history"]) == 1 and "Open threads" in data["sections"]
    assert data["history"][0]["date"] == "2026-10-06" and "[PHI:name]" in data["history"][0]["text"]


def test_context_project(vault):
    _, data = run(vault, "context", "ED rules", "--log", "1")
    assert data["status"] == "active"
    assert [q["text"] for q in data["open_questions"]] == [
        "- Resolved. *Still open:* which modifier wins?", "- How do we test it?"]
    assert len(data["stakeholders"]) == 2
    assert data["history"] == []  # no daily note links the project; the page's own Log is legacy


def test_context_topic_and_path(vault):
    _, data = run(vault, "context", "topics/emergency-documentation")
    assert data["aliases"] == ["ED", "emergency department"]
    # computed from daily notes, not the page's (legacy) table: both linked with the topic on 2026-10-01
    assert [(r["slug"], r["mentions"], r["last"]) for r in data["people"]] == [
        ("mike-jones", 1, "2026-10-01"), ("sarah-chen", 1, "2026-10-01")]


def test_context_ambiguous_exits_nonzero(vault):
    p = subprocess.run([sys.executable, str(TOOLS / "brain.py"), "context", "Sarah", "--root", str(vault)],
                       capture_output=True, text=True)
    assert p.returncode == 1 and "ambiguous" in p.stdout


# --- today ---------------------------------------------------------------------------------------


def test_today_ranking_and_signals(vault):
    _, d = run(vault, "today", "--date", DAY.isoformat())
    assert d["weekday"] == "Wednesday" and d["week"] == ["2026-10-05", "2026-10-11"]
    assert d["recent_dailies"] == ["2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07"]
    order = [i["task"].split()[0:2] for i in d["items"]]
    assert order == [
        ["Send", "rules"],     # overdue
        ["Review", "the"],     # due today
        ["Fix", "the"],        # P1
        ["Book", "a"],         # due this week (P3)
        ["Read", "[[topics/modifiers]]"],  # P2
        ["Draft", "the"],      # P3, oldest
        ["Ask", "[[people/mike-jones|Mike"],  # P3, same age, later line
        ["Check", "the"],      # P3, newest
    ]
    by = {i["task"].split()[0]: i for i in d["items"]}
    assert "overdue" in by["Send"]["signals"] and "stale" in by["Send"]["signals"]
    assert by["Review"]["signals"] == ["due-today"]
    assert by["Book"]["signals"] == ["this-week"]
    assert "stale" in by["Draft"]["signals"]  # 16 days old, billing-migration not in the last 5 dailies
    assert "stale" not in by["Ask"]["signals"]  # also old, but Mike is linked recently
    assert by["Draft"]["age"] == 16
    assert by["Ask"]["owner"] == "[[people/mike-jones|Mike Jones]]"
    assert d["unparsed"] == [11]


def test_today_threads(vault):
    md, d = run(vault, "today", "--date", DAY.isoformat())
    assert [t["person"] for t in d["threads"]["owe"]] == ["[[people/sarah-chen|Sarah Chen]]"]
    owed = d["threads"]["owed"][0]
    assert owed["since"] == "2026-09-21" and not owed["stale"]  # Sarah is linked recently
    assert len(d["threads"]["other"]) == 1
    assert "## I owe (1)" in md and "## Waiting on (1)" in md and "unparsed todo lines: 1 (todo.md:11)" in md


# --- who -----------------------------------------------------------------------------------------


def test_who_alias_expansion_and_distinct_days(vault):
    _, d = run(vault, "who", "ED")
    assert d["matched_pages"] == ["topics/emergency-documentation"]
    assert "emergency department" in d["expanded"]
    got = [(p["slug"], p["days"], p["score"], p["last"]) for p in d["people"]]
    assert got == [
        ("sarah-chen", 3, 3, "2026-10-05"),  # 2026-10-05 counted once despite two bullets
        ("sarah-lee", 1, 1, "2026-10-05"),   # under the ### Emergency department heading
        ("mike-jones", 1, 1, "2026-10-01"),  # nested under the ED bullet
    ]
    assert "table" not in d["people"][0]  # the hand-kept tables no longer count
    assert d["people"][0]["role"] == "QA lead"
    assert d["people"][0]["sources"][0] == "[[topics/emergency-documentation]]"
    assert len(d["people"][0]["sources"]) <= 3


def test_who_project_stakeholders(vault):
    _, d = run(vault, "who", "ED rules")
    by = {p["slug"]: p for p in d["people"]}
    assert d["matched_pages"] == ["projects/ed-rules"]
    assert by["sarah-chen"]["stakeholder"] == 1 and by["mike-jones"]["stakeholder"] == 1


def test_who_no_match(vault):
    md, d = run(vault, "who", "modifer")
    assert d["people"] == [] and "[[topics/modifiers|Modifiers]]" in d["near"]
    assert "no people matched" in md


# --- PHI -----------------------------------------------------------------------------------------

ALL_COMMANDS = [
    ["today", "--date", DAY.isoformat(), "--full"],
    ["who", "modifier"],
    ["who", "Mike"],
    ["who", "ED"],
    ["context", "Mike", "--full", "--log", "50"],
    ["context", "modifiers"],
    ["context", "ED rules"],
    ["history", "Mike", "--full", "--archived", "--limit", "0"],
    ["resolve", "Mike", "Sarah", "claim"],
]


@pytest.mark.parametrize("args", ALL_COMMANDS, ids=lambda a: " ".join(a[:2]))
def test_phi_never_printed(vault, args):
    md, js = run(vault, *args)
    for out in (md, json.dumps(js)):
        for value in ("Zebulon", "Quackenbush", PHI_MRN, "<span"):
            assert value not in out, (args, value)


def test_phi_resolve_echoes_only_the_query(vault):
    # resolve echoes the name you asked about, and nothing from the PHI span matches a page.
    _, d = run(vault, "resolve", "Zebulon")
    assert d["results"][0]["status"] == "none"


def test_phi_masked_where_shown(vault):
    md, _ = run(vault, "today", "--date", DAY.isoformat(), "--full")
    assert "Check the claim for [PHI:name]" in md
    assert "[PHI:name]" in run(vault, "context", "Mike")[0]


# --- smoke test on the real vault ------------------------------------------------------------------


REAL_VAULT_EMPTY = not any((ROOT / "daily").glob("*.md")) and not any((ROOT / "people").glob("*.md"))


@pytest.mark.skipif(REAL_VAULT_EMPTY, reason="real vault has no notes yet; runs once there's a daily note or people page")
@pytest.mark.parametrize("args", [
    ["today"], ["today", "--date", "2026-09-22"], ["who", "drg"], ["who", "AUDIT-77"], ["who", "nothing-here"],
    ["context", "Sarah"], ["context", "audit-77"], ["context", "drg"],
    ["history", "Sarah"], ["history", "drg", "--archived", "--since", "2026-10-01"], ["resolve", "Kyle", "Sarah", "benefits"],
], ids=lambda a: " ".join(a))
def test_smoke_real_vault(args):
    for extra in ([], ["--json"]):
        p = subprocess.run([sys.executable, str(TOOLS / "brain.py"), *args, *extra],
                           capture_output=True, text=True)
        assert p.returncode in (0, 1) and p.stderr == "", p.stderr
        assert p.stdout.strip()


# --- history, mention tables, archives -----------------------------------------------------------


def test_history_from_daily_notes(vault):
    md, d = run(vault, "history", "Mike")
    assert d["key"] == "people/mike-jones" and d["total"] == 3
    assert [(e["date"], e["section"]) for e in d["entries"]] == [
        ("2026-09-21", "Meetings"), ("2026-10-01", "Meetings"), ("2026-10-06", "Notes")]
    assert d["entries"][-1]["source"] == "[[daily/2026-10-06]]" and "[PHI:name]" in md
    _, d = run(vault, "history", "Mike", "--limit", "1")
    assert d["total"] == 3 and len(d["entries"]) == 1


def test_history_parent_bullet_counts(vault):
    # The sub-bullet under the ED sync bullet is about the topic too.
    _, d = run(vault, "history", "topics/emergency-documentation")
    assert [e["date"] for e in d["entries"]] == ["2026-10-01", "2026-10-01"]


def test_history_archived_and_since(vault):
    _, d = run(vault, "history", "Mike", "--archived")
    arch = [e for e in d["entries"] if e["section"] == "archived log"]
    assert len(arch) == 1 and arch[0]["text"].startswith("kickoff (archived)")
    assert arch[0]["source"] == "[[archive/logs/2026-09]]"
    assert d["entries"][0]["section"] == "Meetings"  # same day: the daily note comes first
    _, d = run(vault, "history", "Mike", "--since", "2026-10-01")
    assert [e["date"] for e in d["entries"]] == ["2026-10-01", "2026-10-06"]


def test_history_ambiguous_exits_nonzero(vault):
    p = subprocess.run([sys.executable, str(TOOLS / "brain.py"), "history", "Sarah", "--root", str(vault)],
                       capture_output=True, text=True)
    assert p.returncode == 1 and "ambiguous" in p.stdout


def test_mention_tables(vault):
    t = bl.mention_tables(vault)
    assert t["topics/emergency-documentation"] == {
        "sarah-chen": {"mentions": 1, "last": "2026-10-01"}, "mike-jones": {"mentions": 1, "last": "2026-10-01"}}
    assert t["projects/billing-migration"] == {"mike-jones": {"mentions": 1, "last": "2026-09-21"}}
    assert not any(k.startswith(("people/", "daily/")) for k in t)


def test_done_to_archive():
    line = VAULT["todo.md"].split("\n").index(next(
        x for x in VAULT["todo.md"].split("\n") if x.startswith("- [x] Set up laptop"))) + 1
    assert bl.done_to_archive(VAULT["todo.md"], DAY) == {"2026-09": [line]}
    assert bl.done_to_archive(VAULT["todo.md"], date(2026, 9, 30)) == {}  # same month stays


def test_today_archive_due(vault):
    md, d = run(vault, "today", "--date", DAY.isoformat())
    (month, nums), = d["archive_due"].items()
    assert month == "2026-09" and len(nums) == 1
    assert "archive due: 1 done items from 2026-09 → archive/todo/2026-09.md" in md


def test_people_index(vault):
    sys.path.insert(0, str(ROOT / ".claude" / "hooks"))
    import people_index
    out = people_index.build(vault)
    assert "### [[topics/emergency-documentation|Emergency documentation]]" in out
    assert "| [[people/sarah-chen\\|Sarah Chen]] | 1 | 2026-10-01 |" in out
    assert out.index("## Topics") < out.index("### [[projects/billing-migration|Billing migration]]")
    for value in ("Zebulon", "Quackenbush", PHI_MRN, "<span"):
        assert value not in out
    assert people_index.write(vault) is True and people_index.write(vault) is False


# --- prs (GitHub via gh; faked here, no network) -------------------------------------------------

def _pr(number, title, state="OPEN", author="tester_acme", decision=None, reviews=(), comments=(),
        commits=("2026-11-01T10:00:00Z",), requested=(), merged=None, draft=False, checks="SUCCESS"):
    return {
        "number": number, "title": title, "url": f"https://github.com/acme-corp/webapp/pull/{number}",
        "state": state, "isDraft": draft, "reviewDecision": decision, "mergedAt": merged,
        "closedAt": merged, "updatedAt": "2026-11-06T12:00:00Z", "author": {"login": author},
        "repository": {"nameWithOwner": "acme-corp/webapp"},
        "reviewRequests": {"nodes": [{"requestedReviewer": {"login": r}} for r in requested]},
        "assignees": {"nodes": []},
        "reviews": {"nodes": [{"author": {"login": a}, "state": s, "submittedAt": t} for a, s, t in reviews]},
        "comments": {"nodes": [{"author": {"login": a}, "createdAt": t} for a, t in comments]},
        "commits": {"nodes": [{"commit": {"committedDate": c, "statusCheckRollup": {"state": checks}}}
                              for c in commits]},
    }


def _fake_gh(prs_by_role):
    calls = []

    def fetch(args):
        calls.append(args)
        if args[:2] == ["api", "user"]:
            return {"login": "tester_acme"}
        assert args[:2] == ["api", "graphql"]
        query = args[-1]
        assert "user-review-requested:tester_acme" in query and "updated:>=2026-11-05" in query
        return {"data": {role: {"nodes": nodes} for role, nodes in prs_by_role.items()}}
    return fetch, calls


def test_prs_since_last_marker_and_actions(vault, tmp_path):
    extra = tmp_path / "v"
    for rel, text in VAULT.items():
        (extra / rel).parent.mkdir(parents=True, exist_ok=True)
        (extra / rel).write_text(text, encoding="utf-8")
    (extra / "directory.tsv").write_text(
        DIRECTORY + "Mike\tJones\tSoftware Engineer II - Platform\tRemote, NY\tmjones3@acme.example\n", encoding="utf-8")
    (extra / "brain.config.json").write_text('{"github": {"login_suffix": "_acme"}}', encoding="utf-8")
    (extra / "daily/2026-11-05.md").write_text(
        "---\ndate: 2026-11-05\ntype: daily\n---\n# 2026-11-05\n## Notes\n"
        "- **PR sync** (through 2026-11-05T09:00Z): nothing new\n")
    (extra / "todo.md").write_text(VAULT["todo.md"].replace(
        "## Open\n", "## Open\n- [ ] Land [webapp#101](x) — me — none — P2 — [[daily/2026-11-05]]\n"))
    approved = _pr(101, "[ABC-1] Approved one", decision="APPROVED", checks="FAILURE",
                   reviews=[("mjones3_acme", "APPROVED", "2026-11-05T12:00:00Z"),
                            ("tester_acme", "COMMENTED", "2026-11-05T13:00:00Z")],
                   comments=[("github-actions", "2026-11-05T12:30:00Z")])
    merged = _pr(102, "Merged one", state="MERGED", merged="2026-11-06T08:00:00Z")
    quiet = _pr(103, "Old one", state="MERGED", merged="2026-10-01T08:00:00Z")
    to_review = _pr(104, "Their PR", author="mjones3_acme", requested=["tester_acme", "some-team"],
                    commits=["2026-11-06T07:00:00Z"])
    rereview = _pr(105, "Reviewed before", author="mjones3_acme",
                   reviews=[("tester_acme", "COMMENTED", "2026-11-05T10:00:00Z")],
                   commits=["2026-11-05T09:30:00Z", "2026-11-06T09:00:00Z"])
    replied = _pr(106, "Author replied", author="mjones3_acme",
                  reviews=[("tester_acme", "CHANGES_REQUESTED", "2026-11-05T10:00:00Z")],
                  comments=[("mjones3_acme", "2026-11-06T09:00:00Z")], commits=["2026-11-05T09:00:00Z"])
    fetch, calls = _fake_gh({"author": [approved, merged, quiet], "review_requested": [to_review],
                             "assignee": [], "reviewed": [rereview, approved, replied]})
    d = brain.cmd_prs(extra, now="2026-11-06T18:00Z", fetch=fetch)
    assert d["since"] == "2026-11-05T09:00Z" and d["since_source"] == "marker" and not d["errors"]
    assert len(calls) == 2  # one user lookup, one GraphQL search: no back-to-back REST searches
    by = {p["number"]: p for p in d["prs"]}
    assert 103 not in by  # nothing since the marker, and not open
    assert by[101]["action"] == "approved: land it (checks failing)"
    assert by[101]["roles"] == ["author", "reviewed"]
    assert [e["what"] for e in by[101]["events"]] == ["approved"]  # bot comment and my own review dropped
    assert by[101]["events"][0]["who"] == "[[people/mike-jones|Mike Jones]]"  # login → directory email → page
    assert by[101]["refs"] == ["todo.md:4"]  # the "webapp#101" todo added above
    assert by[102]["action"].startswith("merged") and by[102]["events"][-1]["what"] == "merged"
    assert by[104]["action"] == "review requested: review it" and by[104]["requested"][0] == "me"
    assert by[105]["action"] == "re-review: new commits since my last review"
    assert by[106]["action"] == "author replied to my review: read and respond"  # replies, no new commits
    md = brain.render_prs(d)
    assert "**PR sync** (through 2026-11-06T18:00Z)" in md and "## Reviewing / assigned (3)" in md


def test_prs_gh_failure_is_reported_not_raised(vault):
    def fetch(args):
        raise RuntimeError("gh: not logged in")
    d = brain.cmd_prs(vault, since="2026-11-01T00:00Z", now="2026-11-06T18:00Z", fetch=fetch)
    assert d["prs"] == [] and "not logged in" in d["errors"][0] and d["since_source"] == "argument"


def test_prs_vault_refs_skip_done_and_short_numbers(tmp_path):
    (tmp_path / "todo.md").write_text(
        "# To-do\n## Open\n- [ ] Fix #4 and PR #4 — me — none — P2 — [[daily/2026-11-05]]\n"
        "- [ ] Unrelated #44 and step #4b — me — none — P2 — [[daily/2026-11-05]]\n"
        "## Done\n- [x] PR #4 old — me — none — P2 — [[daily/2026-11-01]] — done 2026-11-02\n")
    assert brain.vault_refs(tmp_path, "acme-corp/repo", 4, "No ticket") == ["todo.md:3"]


def _threads(pr, *threads):
    pr["reviewThreads"] = {"nodes": [{"isResolved": r, "comments": {"nodes": [{"author": {"login": a}}]}}
                                     for a, r in threads]}
    return pr


def test_prs_open_snapshot_groups_and_actions(vault):
    me = "tester_acme"
    draft = _pr(201, "Draft one", draft=True)
    parked = _pr(202, "[ABC-2] Demo branch - do not merge", draft=True)
    threads = _threads(_pr(203, "Has threads"), ("mjones3_acme", False), (me, False), ("x", True))
    waiting = _pr(204, "Waiting", requested=["mjones3_acme"])
    to_review = _pr(205, "Their PR", author="mjones3_acme", requested=[me])
    rereview = _pr(206, "Pushed since", author="mjones3_acme",
                   reviews=[(me, "COMMENTED", "2026-11-05T10:00:00Z")], commits=["2026-11-06T09:00:00Z"])
    my_threads = _threads(_pr(207, "My threads open", author="mjones3_acme",
                              reviews=[(me, "COMMENTED", "2026-11-05T10:00:00Z")],
                              commits=["2026-11-04T09:00:00Z"]), (me, False))
    merged = _pr(208, "Gone", state="MERGED", merged="2026-11-06T08:00:00Z")
    calls = []

    def fetch(args):
        calls.append(args)
        if args[:2] == ["api", "user"]:
            return {"login": me}
        q = args[-1]
        assert "is:open author:tester_acme" in q and "commenter:tester_acme" in q
        assert "reviewThreads" in q and "updated:" not in q  # a snapshot, no sync window
        return {"data": {"author": {"nodes": [draft, parked, threads, waiting, merged]},
                         "review_requested": {"nodes": [to_review]}, "assignee": {"nodes": []},
                         "commented": {"nodes": [my_threads]}, "reviewed": {"nodes": [rereview, my_threads]}}}
    d = brain.cmd_prs_open(vault, today=date(2026, 11, 7), fetch=fetch)
    assert len(calls) == 2 and not d["errors"]
    by = {p["number"]: p for p in d["prs"]}
    assert 208 not in by  # only open PRs
    assert by[201]["action"] == "draft: finish and mark ready"
    assert by[202]["action"].startswith("parked on purpose")
    assert by[203]["action"] == "unresolved review threads: reply or fix"
    assert (by[203]["unresolved_threads"], by[203]["my_unresolved_threads"]) == (2, 1)
    assert by[204]["action"] == "waiting on review from mjones3_acme"
    assert by[205]["action"] == "review requested: review it"
    assert by[206]["action"] == "new commits since my last review: re-review"
    assert by[207]["action"] == "my review threads still unresolved: check the replies"
    assert by[207]["roles"] == ["commented", "reviewed"] and by[201]["idle_days"] == 1
    md = brain.render_prs_open(d)
    assert "## Mine (open or draft) (4)" in md and "## Asked to review / assigned (1)" in md
    assert "## Commented on / reviewed, still open (2)" in md and "PR sync" not in md


def test_prs_open_gh_failure_is_reported(vault):
    def fetch(args):
        raise RuntimeError("not logged in")
    d = brain.cmd_prs_open(vault, today=date(2026, 11, 7), fetch=fetch)
    assert d["prs"] == [] and "not logged in" in d["errors"][0]
