#!/usr/bin/env python3
"""PII/PHI guard for the work-brain vault.

Personal data doesn't belong in these notes: not people's government IDs, card numbers,
outside contact details, birth dates or home addresses, and (in healthcare mode) nothing
that identifies a patient or member. Secrets (API keys, private keys) don't either. If some
ever lands in a note, it must be quarantined until it's removed:

    <span class="phi" data-phi="TYPE">value</span>

and any note with a span needs `phi: true` and `tags: [phi]` in its frontmatter. (The
names say "phi" for history; the guard covers PII in general.)

As a Claude Code PreToolUse hook (Write|Edit|MultiEdit) this reads the tool call from
stdin and exits 2, with the reason on stderr, when a write to a note would add PII-like
text outside a span or break the frontmatter flag. Untagged text that was already in the
file (say, from a hand edit in Obsidian) doesn't block an edit; the pre-commit check
reports it instead.

Settings come from brain.config.json at the vault root (see README): `work_email_domains`
(emails there aren't flagged) and `guard.healthcare` (patient/member/MRN rules).

From the command line:
    phi_guard.py --check [FILE ...]   report untagged PII-like text (exit 1 if any)
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
SKIP_DIRS = {".claude", ".obsidian", ".trash", ".git", ".venv", "node_modules"}
# Gitignored, never committed or pushed: writes there are still checked, but the
# index and --check skip them so they don't name local files or block commits.
LOCAL_ONLY_DIRS = {"private"}
PHI_TYPES = ("name", "mrn", "ssn", "dob", "phone", "email", "address", "id", "date", "card", "secret",
             "other")
NOT_PHI = "<!-- not-phi -->"
SSH_GIT_USER = "git"  # git@github.com is an SSH login, not a person's email
CONFIG_FILE = "brain.config.json"
# RFC 2606 / 6761 reserved names: never a real mailbox, so examples in docs can use them.
RESERVED_DOMAINS = frozenset({"example.com", "example.org", "example.net"})
RESERVED_TLDS = frozenset({"example", "test", "invalid", "localhost"})


def load_config(root: Optional[Path] = None) -> dict:
    """brain.config.json at the vault root, or {} if it's missing or unreadable.

    A broken config never disables the guard: every setting falls back to the strict default
    (no work domains allowed, healthcare rules on)."""
    try:
        data = json.loads(((root or ROOT) / CONFIG_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def work_domains(cfg: dict) -> Set[str]:
    raw = cfg.get("work_email_domains") or []
    if isinstance(raw, str):
        raw = [raw]
    return {d.strip().lower().lstrip("@") for d in raw if isinstance(d, str) and d.strip()}


def healthcare_on(cfg: dict) -> bool:
    """Patient/member/MRN rules. On unless the config explicitly turns them off."""
    guard = cfg.get("guard") if isinstance(cfg.get("guard"), dict) else {}
    return guard.get("healthcare", True) is not False


KIND_LABEL = {
    "ssn": "SSN",
    "phone": "phone number",
    "email": "outside email address",
    "digits": "7+ digit number",
    "mrn": "MRN",
    "id": "account/member/ID-style number",
    "date": "non-ISO date",
    "dob": "birth date",
    "name": "name next to a person keyword (patient, member, student…)",
    "number": "number next to a person keyword (patient, member, student…)",
    "address": "street address",
    "card": "payment card number",
    "govid": "government or institutional ID (passport, license, student/employee ID)",
    "secret": "API key, token or private key",
}
# When two detectors match the same text, the more specific one names the finding.
KIND_PRIORITY = ["secret", "card", "dob", "ssn", "govid", "email", "phone", "address", "mrn", "id", "digits",
                 "date", "name", "number"]
SUGGESTED_TYPE = {
    "ssn": "ssn", "phone": "phone", "email": "email", "digits": "id", "mrn": "mrn", "id": "id",
    "date": "date", "dob": "dob", "name": "name", "number": "id", "address": "address",
    "card": "card", "govid": "id", "secret": "secret",
}

# --- PHI spans ---------------------------------------------------------------

SPAN_RE = re.compile(r'<span class="phi"(?: data-phi="([^"]*)")?>(.*?)</span>')
SPAN_OPEN_RE = re.compile(r'<span class="phi"')
FENCE_RE = re.compile(r"^(```|~~~).*?^\1", re.M | re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
WIKILINK_RE = re.compile(r"\[\[[^\]\n]*\]\]")


@dataclass
class Spans:
    plain: str  # the text with span tags removed
    covered: List[Tuple[int, int]] = field(default_factory=list)  # span contents, in plain offsets
    types: List[str] = field(default_factory=list)
    lines: List[int] = field(default_factory=list)
    malformed: int = 0


def code_ranges(text: str) -> List[Tuple[int, int]]:
    """Fenced and inline code. Spans shown as code are examples, not tags."""
    ranges = [m.span() for m in FENCE_RE.finditer(text)]
    for m in INLINE_CODE_RE.finditer(text):
        if not any(s <= m.start() < e for s, e in ranges):
            ranges.append(m.span())
    return ranges


def parse_spans(text: str) -> Spans:
    code = code_ranges(text)

    def in_code(i: int) -> bool:
        return any(s <= i < e for s, e in code)

    parts: List[str] = []
    result = Spans(plain="")
    pos = plen = 0
    for m in SPAN_RE.finditer(text):
        if in_code(m.start()):
            continue
        before = text[pos:m.start()]
        parts.append(before)
        plen += len(before)
        inner = m.group(2)
        result.covered.append((plen, plen + len(inner)))
        result.types.append(m.group(1) or "")
        result.lines.append(text.count("\n", 0, m.start()) + 1)
        parts.append(inner)
        plen += len(inner)
        pos = m.end()
    parts.append(text[pos:])
    result.plain = "".join(parts)
    opens = sum(1 for m in SPAN_OPEN_RE.finditer(text) if not in_code(m.start()))
    result.malformed = opens - len(result.types)
    return result


# --- frontmatter ---------------------------------------------------------------

FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)


def phi_frontmatter(text: str) -> Tuple[bool, bool]:
    """(has `phi: true`, has `phi` in tags)."""
    m = FRONTMATTER_RE.match(text)
    if not m:
        return False, False
    fm = m.group(1)
    flag = re.search(r"^phi:\s*true\s*$", fm, re.M | re.I) is not None
    tags: List[str] = []
    inline = re.search(r"^tags:\s*\[([^\]]*)\]", fm, re.M)
    block = re.search(r"^tags:\s*\n((?:[ \t]*-[^\n]*\n?)+)", fm, re.M)
    if inline:
        tags = inline.group(1).split(",")
    elif block:
        tags = [line.strip()[1:] for line in block.group(1).splitlines()]
    return flag, "phi" in {t.strip().strip("'\"#") for t in tags}


def frontmatter_problems(text: str) -> List[str]:
    """Span/frontmatter consistency problems. Messages carry no counts so they can be diffed."""
    spans = parse_spans(text)
    problems = []
    if spans.malformed:
        problems.append('malformed PHI span; use exactly <span class="phi" data-phi="TYPE">value</span> on one line')
    bad = sorted({t for t in spans.types if t not in PHI_TYPES})
    if bad:
        shown = ", ".join(repr(t) if t else "(missing)" for t in bad)
        problems.append(f"unknown PHI span type {shown}; use one of: {', '.join(PHI_TYPES)}")
    if spans.types:
        flag, tag = phi_frontmatter(text)
        if not flag:
            problems.append("note has PHI spans but its frontmatter lacks `phi: true`")
        if not tag:
            problems.append("note has PHI spans but its frontmatter tags lack `phi`")
    return problems


def stale_flag(text: str) -> bool:
    return phi_frontmatter(text)[0] and not parse_spans(text).types


# --- detectors -------------------------------------------------------------------

MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
NON_ISO_DATE = (
    r"(?:\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|\d{1,2}-\d{1,2}-(?:\d{4}|\d{2})"
    rf"|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}|\d{{1,2}} {MONTH} \d{{4}})"
)
ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

SSN_RE = re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])")
PHONE_RE = re.compile(r"(?<![\w-])(?:\+?1[-. ])?(?:\(\d{3}\) ?|\d{3}[-. ])\d{3}[-. ]\d{4}(?![\d-])")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
LONG_DIGITS_RE = re.compile(r"(?<!\d)\d{7,}(?!\d)")
ID_RE = re.compile(
    r"(?<![\w-])(?:[A-Za-z]{1,5}[-#]?\d{5,}[A-Za-z0-9]*|\d{2,}[A-Za-z]{1,3}\d{3,}[A-Za-z0-9]*)(?![\w-])"
)
TICKET_RE = re.compile(r"[A-Z][A-Z0-9]{1,9}-[1-9]\d{0,4}")  # AUD-123, CLAIMS-4521
CONTEXT_ID_RE = re.compile(
    r"\b(?P<k>claim|acct|account|member|policy|subscriber|mrn|encounter|patient|visit|invoice"
    r"|guarantor|medicaid|medicare)s?\b(?: +(?:id|number|num|no\.?))? *[:#]? *"
    r"(?P<v>[A-Za-z0-9][A-Za-z0-9-]*\d[A-Za-z0-9-]*)",
    re.I,
)
HEALTHCARE_ID_KEYS = {"mrn", "encounter", "patient", "guarantor", "medicaid", "medicare", "subscriber"}
# Government and institutional IDs: the label, then a value with a digit and at least 5 characters.
GOVID_RE = re.compile(
    r"\b(?:passport|driver'?s?[ -]licen[cs]e|licen[cs]e|student|employee|badge|national[ -]insurance"
    r"|national|tax|TIN|ITIN|NHS|SIN|aadhaar)(?: +(?:id|number|num|no\.?|#))? *[:#]? *"
    r"(?P<v>(?=[A-Za-z0-9-]*\d)[A-Za-z0-9][A-Za-z0-9-]{4,})",
    re.I,
)
# Payment cards written in groups (4-4-4-x, or Amex 4-6-5); a run without separators is already
# caught as 7+ digits. Only numbers that pass the Luhn checksum count, so ticket and phone
# numbers that happen to group the same way don't.
CARD_RE = re.compile(
    r"(?<![\w-])(?:\d{4}(?:[ -]\d{4}){2}[ -]\d{1,7}|\d{4}[ -]\d{6}[ -]\d{5})(?![\w-])"
)
# Secrets with fixed, unmistakable shapes (no generic "long random string" rule: too noisy).
SECRET_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"            # AWS access key ID
    r"|\bgh[pousr]_[A-Za-z0-9]{36,}\b"           # GitHub token
    r"|\bgithub_pat_[A-Za-z0-9_]{50,}\b"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}\b"         # Slack token
    r"|\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}\b"  # Anthropic / OpenAI style keys
    r"|\bAIza[0-9A-Za-z_-]{35}\b"                # Google API key
    r"|\bglpat-[A-Za-z0-9_-]{20,}\b"             # GitLab token
)


# Card networks' leading digits: Visa 4, Mastercard 51-55 / 2221-2720, Amex 34/37, Discover 6.
CARD_PREFIX_RE = re.compile(r"^(?:4|5[1-5]|2(?:2[2-9]|[3-6]\d|7[01]|720)|3[47]|6)")


def card_like(digits: str) -> bool:
    return 13 <= len(digits) <= 19 and bool(CARD_PREFIX_RE.match(digits)) and luhn_ok(digits)


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, c in enumerate(reversed(digits)):
        n = int(c)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0
NON_ISO_DATE_RE = re.compile(rf"(?<![\w/.-]){NON_ISO_DATE}(?![\w/-])")
DOB_RE = re.compile(
    r"(?:\bdob\b|\bd\.o\.b\b\.?|\bdate of birth\b|\bbirth ?date\b|\bborn\b) *(?:on|in|is|was|of)? *[:=-]? *"
    rf"(?P<v>\d{{4}}-\d{{2}}-\d{{2}}|{NON_ISO_DATE}|(?:19|20)\d{{2}}\b)",
    re.I,
)
STREET = (
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl"
    r"|Terrace|Ter|Parkway|Pkwy|Circle|Cir|Highway|Hwy|Trail|Trl)"
)
ADDRESS_RE = re.compile(
    rf"\b\d{{1,6}} +(?:[NSEW]\.? +)?(?:[A-Z][A-Za-z]+\.? +){{1,3}}{STREET}\b\.?"
    r"(?:,? +(?:Apt|Suite|Ste|Unit)\.? *#?\w+)?"
)
PO_BOX_RE = re.compile(r"\bP\.? ?O\.? +Box +\d+\b", re.I)

# Person keywords: a name or number in the same sentence is probably about a real person.
# General ones always apply; healthcare ones (patients, MRNs) only with guard.healthcare on.
GENERAL_KEYWORDS = (
    r"members?|dob|date of birth|subscribers?|beneficiar(?:y|ies)|insured|policyholders?"
    r"|students?|applicants?|minors?"
)
# Not keywords, on purpose: "tenant" (a SaaS customer account) and "candidate" (candidate codes,
# release candidates) are everyday software words; they made 15 false flags in a 183-note test vault.
HEALTHCARE_KEYWORDS = r"patients?|mrn|guarantors?|(?-i:[Pp]ts?)"  # "PT" (Pacific Time) isn't "pt"


def _keyword_re(healthcare: bool) -> "re.Pattern[str]":
    words = GENERAL_KEYWORDS + ("|" + HEALTHCARE_KEYWORDS if healthcare else "")
    return re.compile(rf"\b(?:(?P<word>{words})\b|policy *#)", re.I)


KEYWORD_RE = _keyword_re(True)
KEYWORD_RE_GENERAL = _keyword_re(False)
PLURAL_KEYWORDS = {"patients", "members", "subscribers", "guarantors", "beneficiaries", "policyholders",
                   "pts", "students", "applicants", "minors"}
# "pod member", "team member", "release candidate", "grad student": work vocabulary, not PII.
KEYWORD_PRE_OK = re.compile(
    r"\b(?:team|pod|staff|board|org|group|squad|crew|family|core|founding|committee|cohort|panel"
    r"|guild|chapter|release|grad|graduate|fellow|multi)[ -]+$",
    re.I,
)
# "patient access", "member services", "members of", "student loans", "candidate list":
# department, product and process names. "All Patient Refined DRG": the APR-DRG grouper.
KEYWORD_POST_OK = re.compile(
    r"^(?:[ -]+(?:access|financial|experience|portal|accounting|responsibility|statements?|liability"
    r"|pay|payments?|facing|services|engagement|satisfaction|safety|intake|care|journey|outreach"
    r"|refined|of|loans?|success|affairs|body|council|union|government|handbook|list|pool|pipeline"
    r"|tracking|portal|isolation|app|apps)\b)",
    re.I,
)
BOUNDARY_RE = re.compile(r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)[.;!?](?=\s|$)|\n")
NAME_RE = re.compile(
    r"\b(?:(?:Mr|Mrs|Ms|Miss|Dr)\.? +[A-Z][A-Za-z'-]+|[A-Z][a-z'-]+(?: +[A-Z]\.)? +[A-Z][A-Za-z'-]+)\b"
)
NEAR_NUMBER_RE = re.compile(r"(?<![\w-])\d{4,}(?![\w-])")
YEAR_RE = re.compile(r"(?:19|20)\d{2}")
NAME_STOP = {
    "The", "This", "That", "These", "Those", "A", "An", "And", "Or", "But", "If", "In", "On", "At",
    "For", "From", "To", "With", "Our", "My", "His", "Her", "Their", "Its", "We", "It", "Also",
    "Claude", "Code", "Epic", "Cerner", "Obsidian", "Slack", "Teams", "Jira", "Confluence",
    "Outlook", "Audit", "Claim", "Claims", "Pod", "Team", "Access", "Services", "Portal", "Data",
    "Medicare", "Medicaid", "GitHub", "Google", "Notion", "Zoom", "Linear", "Canvas", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    "Sunday", "January", "February", "March", "April", "June", "July", "August", "September",
    "October", "November", "December", "Rule", "Setup", "Tips", "Morning", "End",
}
KEYWORD_WINDOW_BEFORE = 40
KEYWORD_WINDOW_AFTER = 50


@dataclass(frozen=True)
class Finding:
    kind: str
    text: str
    start: int
    end: int
    line: int


# Long numeric IDs inside URLs (a pull request, a dashboard, a Databricks alert) are code-object
# IDs, not personal data. Only digit and ID findings inside a URL are skipped; names, emails,
# secrets and the rest are still checked.
URL_RE = re.compile(r"https?://[^\s)\]>`\"']+")
URL_SAFE_KINDS = {"digits", "id"}


@dataclass(frozen=True)
class Settings:
    domains: frozenset = frozenset()
    healthcare: bool = True


def settings(root: Optional[Path] = None) -> Settings:
    cfg = load_config(root)
    return Settings(frozenset(work_domains(cfg)), healthcare_on(cfg))


def _candidates(plain: str, known: Set[str], cfg: Settings) -> Iterator[Tuple[str, int, int]]:
    urls = [m.span() for m in URL_RE.finditer(plain)]
    for kind, start, end in _raw_candidates(plain, known, cfg):
        if kind in URL_SAFE_KINDS and any(s <= start and end <= e for s, e in urls):
            continue
        yield kind, start, end


def _raw_candidates(plain: str, known: Set[str], cfg: Settings) -> Iterator[Tuple[str, int, int]]:
    for kind, regex in (
        ("ssn", SSN_RE), ("phone", PHONE_RE), ("digits", LONG_DIGITS_RE),
        ("date", NON_ISO_DATE_RE), ("address", ADDRESS_RE), ("address", PO_BOX_RE),
        ("secret", SECRET_RE),
    ):
        for m in regex.finditer(plain):
            yield kind, m.start(), m.end()
    for m in CARD_RE.finditer(plain):
        if card_like(re.sub(r"\D", "", m.group())):
            yield "card", m.start(), m.end()
    for m in EMAIL_RE.finditer(plain):
        domain = m.group(1).lower()
        local = m.group().split("@", 1)[0].lower()
        if local == SSH_GIT_USER:
            continue
        if any(domain == d or domain.endswith("." + d) for d in cfg.domains | RESERVED_DOMAINS):
            continue
        if domain.rsplit(".", 1)[-1] in RESERVED_TLDS:
            continue
        yield "email", m.start(), m.end()
    for m in ID_RE.finditer(plain):
        if not TICKET_RE.fullmatch(m.group()):
            yield "id", m.start(), m.end()
    for m in CONTEXT_ID_RE.finditer(plain):
        key = m.group("k").lower()
        if not cfg.healthcare and key in HEALTHCARE_ID_KEYS:
            continue
        v = m.group("v")
        if sum(c.isdigit() for c in v) >= 5 and not ISO_DATE_RE.fullmatch(v):
            yield ("mrn" if key == "mrn" else "id"), m.start("v"), m.end("v")
    for m in GOVID_RE.finditer(plain):
        v = m.group("v")
        if sum(c.isdigit() for c in v) >= 4 and not ISO_DATE_RE.fullmatch(v) and not TICKET_RE.fullmatch(v):
            yield "govid", m.start("v"), m.end("v")
    for m in DOB_RE.finditer(plain):
        yield "dob", m.start("v"), m.end("v")
    yield from _keyword_neighbors(plain, known, cfg)


def _keyword_neighbors(plain: str, known: Set[str], cfg: Settings) -> Iterator[Tuple[str, int, int]]:
    """Names or numbers in the same sentence as a person keyword (patient, member, student…)."""
    links = [m.span() for m in WIKILINK_RE.finditer(plain)]
    bounds = [m.span() for m in BOUNDARY_RE.finditer(plain)]
    for k in (KEYWORD_RE if cfg.healthcare else KEYWORD_RE_GENERAL).finditer(plain):
        if KEYWORD_PRE_OK.search(plain[max(0, k.start() - 20):k.start()]):
            continue
        if KEYWORD_POST_OK.match(plain[k.end():k.end() + 30]):
            continue
        lo = max([0, k.start() - KEYWORD_WINDOW_BEFORE] + [e for s, e in bounds if e <= k.start()])
        hi = min([len(plain), k.end() + KEYWORD_WINDOW_AFTER] + [s for s, e in bounds if s >= k.end()])
        for m in NAME_RE.finditer(plain, lo, hi):
            words = re.findall(r"[A-Za-z'-]+", m.group())
            if m.group() in known or any(w in NAME_STOP for w in words):
                continue
            if any(s <= m.start() < e for s, e in links):
                continue
            yield "name", m.start(), m.end()
        word = (k.group("word") or "").lower()
        if word in PLURAL_KEYWORDS:
            continue  # "4000 patients" is a volume, not a person
        for m in NEAR_NUMBER_RE.finditer(plain, lo, hi):
            if not YEAR_RE.fullmatch(m.group()):
                yield "number", m.start(), m.end()


H1_RE = re.compile(r"^# +(.+?)\s*$", re.M)


def page_names(stem: str, text: str) -> Set[str]:
    """Names a people/ page stands for: its slug as words ("sarah-chen" -> "Sarah Chen") and
    its `# H1`, which keeps spellings a slug loses ("Justin McKelvy", "David Rodriguez-Fuentes")."""
    names = set()
    parts = stem.split("-")
    if len(parts) >= 2:
        names.add(" ".join(w.capitalize() for w in parts))
    m = H1_RE.search(text)
    if m and len(m.group(1).split()) >= 2:
        names.add(m.group(1))
    return names


def known_names(root: Path = ROOT) -> Set[str]:
    """Coworkers with a people/ page, by slug and by H1 (see page_names)."""
    names: Set[str] = set()
    for p in (root / "people").glob("*.md"):
        names |= page_names(p.stem, p.read_text(encoding="utf-8", errors="replace"))
    return names


_SETTINGS: Optional[Settings] = None


def _default_settings() -> Settings:
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = settings()
    return _SETTINGS


def find_untagged(text: str, known: Optional[Set[str]] = None,
                  cfg: Optional[Settings] = None) -> List[Finding]:
    """PII-like text that isn't inside a PHI span or on a `<!-- not-phi -->` line.

    `cfg` defaults to brain.config.json at the vault root."""
    spans = parse_spans(text)
    plain = spans.plain
    lines = plain.split("\n")
    cfg = cfg if cfg is not None else _default_settings()
    raw = sorted(set(_candidates(plain, known_names() if known is None else known, cfg)),
                 key=lambda c: (c[1], -(c[2] - c[1]), KIND_PRIORITY.index(c[0])))
    findings: List[Finding] = []
    for kind, start, end in raw:
        if any(f.start <= start and end <= f.end for f in findings):
            continue  # inside a longer finding
        if any(s <= start and end <= e for s, e in spans.covered):
            continue
        line = plain.count("\n", 0, start) + 1
        if NOT_PHI in lines[line - 1]:
            continue
        findings.append(Finding(kind, plain[start:end], start, end, line))
    return findings


# --- hook ------------------------------------------------------------------------


def is_note(path: Path, root: Path = ROOT) -> bool:
    if path.suffix.lower() != ".md":
        return False
    try:
        rel = path.relative_to(root.resolve())
    except ValueError:
        return False
    return not any(part in SKIP_DIRS for part in rel.parts)


def iter_notes(root: Path = ROOT) -> Iterator[Path]:
    for p in sorted(root.rglob("*.md")):
        if is_note(p.resolve(), root) and p.relative_to(root).parts[0] not in LOCAL_ONLY_DIRS:
            yield p


def _target(tool_input: dict, cwd: Optional[str]) -> Optional[Path]:
    fp = tool_input.get("file_path")
    if not fp and tool_input.get("edits"):
        fp = tool_input["edits"][0].get("file_path")
    if not fp:
        return None
    p = Path(os.path.expanduser(fp))
    if not p.is_absolute():
        p = Path(cwd or os.getcwd()) / p
    return p.resolve()


def _apply_edit(text: str, old: str, new: str, replace_all: bool) -> str:
    if old and old in text:
        return text.replace(old, new) if replace_all else text.replace(old, new, 1)
    return text + "\n" + new  # can't simulate; still scan the new text


def _new_findings(before: str, after: str, known: Set[str], cfg: Optional[Settings] = None) -> List[Finding]:
    existing = Counter(f.text for f in find_untagged(before, known, cfg))
    added = []
    for f in find_untagged(after, known, cfg):
        if existing[f.text]:
            existing[f.text] -= 1
        else:
            added.append(f)
    return added


def evaluate(payload: dict, root: Path = ROOT) -> Tuple[int, str]:
    """Return (exit code, stderr message) for one PreToolUse call."""
    tool = payload.get("tool_name", "")
    ti = payload.get("tool_input") or {}
    path = _target(ti, payload.get("cwd"))
    if path is None or not is_note(path, root):
        return 0, ""
    before = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if tool == "Write":
        after = ti.get("content") or ""
    elif tool == "Edit":
        after = _apply_edit(before, ti.get("old_string") or "", ti.get("new_string") or "",
                            bool(ti.get("replace_all")))
    elif tool == "MultiEdit":
        after = before
        for e in ti.get("edits") or []:
            after = _apply_edit(after, e.get("old_string") or "", e.get("new_string") or "",
                                bool(e.get("replace_all")))
    else:
        return 0, ""
    known = known_names(root)
    added = _new_findings(before, after, known, settings(root))
    old_problems = set(frontmatter_problems(before))
    problems = [p for p in frontmatter_problems(after) if p not in old_problems]
    if not added and not problems:
        return 0, ""
    return 2, _message(path.relative_to(root.resolve()).as_posix(), added, problems)


def _message(rel: str, findings: List[Finding], problems: List[str]) -> str:
    out = [f"PII guard: blocked write to {rel}."]
    if findings:
        out.append("Untagged PII-like text:")
        for f in findings:
            shown = "[secret, not shown]" if f.kind in ("secret", "card") else f'"{f.text[:60]}"'
            out.append(f"  line {f.line}: {KIND_LABEL[f.kind]} {shown}"
                       f" (quarantine type data-phi=\"{SUGGESTED_TYPE[f.kind]}\")")
    for p in problems:
        out.append(f"Problem: {p}")
    out += [
        "Personal data (PII/PHI) and secrets are not allowed in this vault (see CLAUDE.md). Real PII: "
        "leave it out and use abstract wording. Don't tag it. A secret: remove it, and rotate it if it "
        "was ever committed.",
        "Work dates that aren't PII: rewrite them as YYYY-MM-DD. A coworker's work email: add the "
        "domain to work_email_domains in brain.config.json.",
        "False positive? Ask the vault owner: fix the detector (with a test), or they approve a "
        "`<!-- not-phi -->` marker on that line. Never wrap a false positive in a PHI span.",
        'Only to quarantine PII already in a note: <span class="phi" data-phi="TYPE">value</span> '
        f"(TYPE: {', '.join(PHI_TYPES)}) plus `phi: true` and `tags: [phi]`, then tell the vault owner.",
    ]
    return "\n".join(out)


def check(paths: List[str], root: Path = ROOT) -> int:
    files = [Path(p).resolve() for p in paths] if paths else list(iter_notes(root))
    known = known_names(root)
    cfg = settings(root)
    bad = 0
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            rel = path.relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = str(path)
        for f in find_untagged(text, known, cfg):
            shown = "[not shown]" if f.kind in ("secret", "card") else f'"{f.text[:60]}"'
            print(f"{rel}:{f.line}: untagged {KIND_LABEL[f.kind]} {shown}")
            bad += 1
        for p in frontmatter_problems(text):
            print(f"{rel}: {p}")
            bad += 1
    if bad:
        print(f"\nPII check: {bad} problem(s). Remove them, or ask the vault owner about false positives.")
    return 1 if bad else 0


DEFAULT_DIRECTORY_FILES = ("directory.tsv", "directory.txt", "directory.csv")


def directory_files(root: Path = ROOT) -> Set[str]:
    """The people-directory export (coworkers' names and emails): never committed."""
    names = set(DEFAULT_DIRECTORY_FILES)
    d = load_config(root).get("directory")
    if isinstance(d, dict) and isinstance(d.get("file"), str) and d["file"].strip():
        names.add(d["file"].strip())
    return names


def staged_directory(root: Path = ROOT) -> int:
    """Pre-commit: refuse if the directory export is staged, whatever it's named."""
    import subprocess
    staged = subprocess.run(["git", "-C", str(root), "diff", "--cached", "--name-only", "--diff-filter=AMRC"],
                            capture_output=True, text=True, check=True).stdout.split("\n")
    bad = sorted(set(staged) & directory_files(root))
    if bad:
        print(f"Commit refused: {', '.join(bad)} is your people directory (coworkers' names and emails) and "
              "stays on this laptop. Unstage it (git rm --cached <file>) and add it to .gitignore.")
        return 1
    return 0


def main(argv: List[str]) -> int:
    if argv[1:2] == ["--check"]:
        return check(argv[2:])
    if argv[1:2] == ["--staged-directory"]:
        return staged_directory()
    try:
        payload = json.load(sys.stdin)
        code, msg = evaluate(payload)
    except Exception as e:  # fail closed: a broken guard must not let writes through
        code, msg = 2, f"PII guard error ({type(e).__name__}: {e}); write blocked. Run tests/ to debug."
    if msg:
        print(msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
