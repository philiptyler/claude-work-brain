"""Tests for the PII/PHI guard, bash guard, and PHI index.

Run: .venv/bin/python -m pytest -q
All PII-looking values here are fabricated (test card numbers, example domains, fake keys).
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
sys.path.insert(0, str(HOOKS))

import bash_guard  # noqa: E402
import phi_guard as pg  # noqa: E402
import phi_index  # noqa: E402

FLAGGED = "---\nphi: true\ntags: [phi]\n---\n"


# Fixed settings, so the tests don't depend on whatever brain.config.json the vault has.
TEST_CFG = pg.Settings(domains=frozenset({"acme-corp.io"}), healthcare=True)
GENERAL_CFG = pg.Settings(domains=frozenset({"acme-corp.io"}), healthcare=False)


def kinds(text, known=frozenset(), cfg=TEST_CFG):
    return [f.kind for f in pg.find_untagged(text, set(known), cfg)]


def span(value, typ):
    return f'<span class="phi" data-phi="{typ}">{value}</span>'


# --- true positives ---------------------------------------------------------------

@pytest.mark.parametrize("text, kind", [
    ("SSN on file is 123-45-6789", "ssn"),
    ("call back at (555) 123-4567", "phone"),
    ("call back at 555-123-4567", "phone"),
    ("call back at +1 555.123.4567", "phone"),
    ("sent to jane.doe@gmail.com", "email"),
    ("forwarded from someone@payer-example.com", "email"),
    ("jane@github.com asked about her bill", "email"),
    ("reply to legit@gmail.com", "email"),
    ("ref 12345678 was written off", "digits"),
    ("account 12345678 was written off", "id"),
    ("see MRN00123456 in the chart", "id"),
    ("claim CLM-0045821 was denied", "id"),
    ("member ID W123456789 on the card", "id"),
    ("claim #88213 bounced", "id"),
    ("MRN: 552301 for the visit", "mrn"),
    ("visit on 09/22/2026 in the ED", "date"),
    ("admitted 9-22-26 overnight", "date"),
    ("seen Sept 22, 2026 in clinic", "date"),
    ("DOB: 3/4/1980", "dob"),
    ("date of birth 1980-03-04", "dob"),
    ("born in 1980", "dob"),
    ("the patient Jane Doe was seen twice", "name"),
    ("Jane Doe, a member since spring, called", "name"),
    ("patient Mr. Smith complained", "name"),
    ("subscriber Robert Roe on the policy", "name"),
    ("patient 4521 was readmitted", "number"),
    ("Pt John Smith was readmitted", "name"),
    ("pt: Jane Doe, seen in the ED", "name"),
    ("pt 4521 was readmitted", "number"),
    ("pts Jane Doe and Robert Roe were readmitted", "name"),
    ("lives at 123 Main Street, Apt 4B", "address"),
    ("mail to 42 N Oak Ave", "address"),
    ("mail to PO Box 1234", "address"),
    # PII beyond healthcare
    ("Visa 4111 1111 1111 1111 exp 12/29", "card"),
    ("amex 3782-822463-10005 on file", "card"),
    ("passport number X1234567 expires soon", "govid"),
    ("driver's license D1234-5678-9012", "govid"),
    ("student ID 20231234 asked for an extension", "govid"),
    ("employee #E-48213 badge reissued", "govid"),
    ("the student Jane Doe failed the quiz", "name"),
    ("applicant Robert Roe withdrew", "name"),
    ("key AKIAABCDEFGHIJKLMNOP in the env", "secret"),
    ("token ghp_" + "a" * 36 + " leaked", "secret"),
    ("-----BEGIN OPENSSH PRIVATE KEY-----", "secret"),
    ("ANTHROPIC_API_KEY=sk-ant-" + "b" * 30, "secret"),
])
def test_detects_phi(text, kind):
    assert kind in kinds(text), kinds(text)


@pytest.mark.parametrize("text", [
    "card 4111 1111 1111 1112 fails the checksum",  # not a real card number
    "build 2026 1201 4455 9012 passed",              # grouped digits; no real card starts with 20
    "Each student cohort meets in Room 4",
    "The student body council meets Fridays with the student success team.",
    "We ship release candidate 2 on 2026-12-15.",
    "Grad student Jane Doe presented",               # "grad student": a role, not a record
    "Our tenant isolation work for the multi tenant setup",
    "The Acme tenant when Sarah Chen enabled the flag for Robert Roe's team",
    'Candidates "Dana Park" and "Lee Ortiz" came from the target list',
    "employee handbook v3 and student loans FAQ",
    "sk-short is not a key",
    "Rotate the AWS key named prod-deploy in Secrets Manager.",
])
def test_new_pii_detectors_stay_quiet_on_work_text(text):
    assert kinds(text) == [], kinds(text)


def test_work_email_domains_come_from_config():
    text = "ping jdoe@acme-corp.io and pat@partner-co.io"
    assert kinds(text) == ["email"]  # only the outside domain
    assert kinds(text, cfg=pg.Settings(domains=frozenset())) == ["email", "email"]


def test_reserved_example_domains_are_never_flagged():
    """README and docs examples (RFC 2606/6761 names) aren't real mailboxes."""
    no_cfg = pg.Settings(domains=frozenset())
    for addr in ["schen@example.com", "a@example.org", "b@mail.example.net", "c@acme.example", "d@x.test"]:
        assert kinds(f"write to {addr}", cfg=no_cfg) == [], addr
    assert kinds("write to e@examples.com", cfg=no_cfg) == ["email"]  # a real domain


def test_healthcare_rules_can_be_turned_off():
    assert "name" in kinds("the patient Jane Doe was seen twice")
    assert kinds("the patient Jane Doe was seen twice", cfg=GENERAL_CFG) == []
    assert kinds("MRN: 552301 for the visit", cfg=GENERAL_CFG) == []
    # general PII still applies with healthcare off
    assert "name" in kinds("the student Jane Doe failed the quiz", cfg=GENERAL_CFG)
    assert "ssn" in kinds("SSN 123-45-6789", cfg=GENERAL_CFG)


def test_config_file_drives_settings(tmp_path):
    assert pg.settings(tmp_path) == pg.Settings(frozenset(), True)  # no config: strict defaults
    (tmp_path / "brain.config.json").write_text(
        '{"work_email_domains": ["@Acme.Example", "acme.io"], "guard": {"healthcare": false}}')
    assert pg.settings(tmp_path) == pg.Settings(frozenset({"acme.example", "acme.io"}), False)
    (tmp_path / "brain.config.json").write_text("{not json")
    assert pg.settings(tmp_path) == pg.Settings(frozenset(), True)  # broken config: still strict


def test_secrets_and_cards_never_echoed(vault):
    secret = "ghp_" + "z" * 36
    code, msg = pg.evaluate({"tool_name": "Write", "tool_input": {
        "file_path": str(vault / "daily/2026-12-02.md"), "content": f"token {secret}\n"}}, vault)
    assert code == 2 and secret not in msg and "[secret, not shown]" in msg


# --- normal work notes pass --------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Met Sarah Chen from the platform team; she prefers Slack over email.",
    "Talked to [[people/sarah-chen|Sarah Chen]] about the patient intake flow.",
    "2026-09-22: kickoff for AUD-123, follow-up AUD-4567 and CLAIMS-12345.",
    "Email jdoe@acme-corp.io or sarah.chen@eu.acme-corp.io with questions.",
    "Every pod member gets read access; ask a team member for the runbook.",
    "The patient access team and member services own that workflow.",
    "Members of the payments squad meet Tuesdays.",
    "An ED claim denied for a missing modifier 25 on CPT 99213.",
    "HCPCS G0378 and revenue code 0450 are in scope.",
    "Claude Code v2.1.280 is installed; Python 3.9.6.",
    "Q4 2026 goal: cut denial rework by 15%. Budget $1,250,000.",
    "About 4000 patients a month hit this edit.",
    "Three P1s today; due 2026-09-25.",
    "The Claude Code docs mention patient safety guidance.",
    "### APR-DRG — All Patient Refined DRG",
    "3M's All Patient Refined DRGs add severity levels.",
    "Sync with [[people/mike-ross]] on 2026-09-23 re: [[projects/checkout-redesign]].",
    "She was born and raised in Dallas.",
    "ssh -T git@github.com to test the key.",
    "git clone git@github.com:acme-corp/webapp.git ~/dev/webapp",
    "PR https://github.com/acme-corp/webapp/pull/14973 and dashboard https://example.com/d/1996458311445401",
    "Meeting Monday 2026-11-30, 10:00 PT with Sarah Chen and Mike Ross.",
    "PT Jane Doe runs physical therapy intake.",
    "About 4000 pts a month hit this edit.",
])
def test_normal_work_notes_pass(text):
    assert kinds(text) == []


DATABRICKS_ALERT = (
    "https://adb-2060395206194017.17.azuredatabricks.net/sql/alerts-v2/1996458311445401"
    "?o=2060395206194017"
)


def test_databricks_workspace_urls_pass():
    assert kinds(f"Low volume alert: {DATABRICKS_ALERT}") == []
    assert kinds(f"[Low volume]({DATABRICKS_ALERT}) fires at half the median") == []


@pytest.mark.parametrize("text, kind", [
    (f"{DATABRICKS_ALERT} then ref 12345678 was written off", "digits"),  # outside the URL
    (f"{DATABRICKS_ALERT} for the patient Jane Doe", "name"),
    ("https://example.com/u?email=jane.doe@gmail.com", "email"),            # emails in URLs still count
    ("https://example.com/k/ghp_" + "q" * 36, "secret"),                      # and secrets
])
def test_url_exemption_is_narrow(text, kind):
    assert kind in kinds(text), kinds(text)


def test_known_coworker_names_are_not_flagged():
    text = "Sarah Chen asked whether the patient timeline view is ready."
    assert kinds(text) == ["name"]
    assert kinds(text, known={"Sarah Chen"}) == []


@pytest.mark.parametrize("stem, h1, name", [
    ("justin-mckelvy", "Justin McKelvy", "Justin McKelvy"),
    ("david-rodriguez-fuentes", "David Rodriguez-Fuentes", "David Rodriguez-Fuentes"),
])
def test_known_names_use_the_page_h1(tmp_path, stem, h1, name):
    """Slugs lose capitals and hyphens; the H1 keeps the spelling notes actually use."""
    (tmp_path / "people").mkdir()
    (tmp_path / "people" / f"{stem}.md").write_text(f"---\ntype: person\n---\n# {h1}\n- **Role:** x\n")
    known = pg.known_names(tmp_path)
    assert name in known
    assert kinds(f"{name} owns the patient timeline view.", known=known) == []


def test_known_names_skip_single_word_h1(tmp_path):
    (tmp_path / "people").mkdir()
    (tmp_path / "people" / "sarah-chen.md").write_text("# Sarah\n")
    assert pg.known_names(tmp_path) == {"Sarah Chen"}


# --- tagging --------------------------------------------------------------------

def test_tagged_phi_passes():
    text = FLAGGED + f"- ED claim for the patient {span('Jane Doe', 'name')}, MRN {span('00123456', 'mrn')}\n"
    assert kinds(text) == []
    assert pg.frontmatter_problems(text) == []


def test_partially_tagged_phi_is_flagged():
    text = FLAGGED + f"- patient {span('Jane Doe', 'name')}, MRN 00123456\n"
    assert kinds(text) == ["mrn"]


def test_spans_need_frontmatter_flag():
    problems = pg.frontmatter_problems(f"- MRN {span('00123456', 'mrn')}\n")
    assert any("phi: true" in p for p in problems)
    assert any("tags" in p for p in problems)


def test_block_style_tags_accepted():
    text = "---\nphi: true\ntags:\n  - work\n  - phi\n---\n" + f"MRN {span('00123456', 'mrn')}\n"
    assert pg.frontmatter_problems(text) == []


def test_unknown_or_missing_span_type():
    assert any("unknown" in p for p in pg.frontmatter_problems(FLAGGED + span("x", "patient")))
    assert any("unknown" in p for p in pg.frontmatter_problems(FLAGGED + '<span class="phi">x</span>'))


def test_malformed_span():
    text = FLAGGED + '<span class="phi" data-phi="mrn">00123456\n</span>'
    assert any("malformed" in p for p in pg.frontmatter_problems(text))


def test_spans_in_code_are_examples():
    text = 'Use `<span class="phi" data-phi="TYPE">value</span>` to tag PHI.\n'
    assert pg.frontmatter_problems(text) == []
    assert pg.parse_spans(text).types == []


def test_not_phi_marker_silences_only_its_line():
    text = "ref 12345678 is a build number <!-- not-phi -->\nref 87654321\n"
    assert [f.line for f in pg.find_untagged(text, set())] == [2]


def test_stale_flag():
    assert pg.stale_flag(FLAGGED + "nothing here\n")
    assert not pg.stale_flag(FLAGGED + span("00123456", "mrn"))


# --- hook -----------------------------------------------------------------------

def payload(tool, path, **tool_input):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": str(path.parent),
            "tool_input": {"file_path": str(path), **tool_input}}


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "daily").mkdir()
    (tmp_path / "people").mkdir()
    (tmp_path / "people" / "sarah-chen.md").write_text("# Sarah Chen\n")
    return tmp_path


def test_write_untagged_blocks(vault):
    code, msg = pg.evaluate(payload("Write", vault / "daily/2026-09-22.md",
                                    content="MRN 00123456\n"), vault)
    assert code == 2
    assert "untagged" in msg.lower() or "Untagged" in msg
    assert 'quarantine type data-phi="mrn"' in msg
    assert "are not allowed in this vault" in msg


def test_write_tagged_passes(vault):
    content = FLAGGED + f"MRN {span('00123456', 'mrn')}\n"
    assert pg.evaluate(payload("Write", vault / "daily/2026-09-22.md", content=content), vault) == (0, "")


def test_write_spans_without_flag_blocks(vault):
    code, msg = pg.evaluate(payload("Write", vault / "daily/x.md",
                                    content=f"MRN {span('00123456', 'mrn')}\n"), vault)
    assert code == 2 and "phi: true" in msg


def test_out_of_scope_paths_pass(vault, tmp_path_factory):
    other = tmp_path_factory.mktemp("elsewhere") / "note.md"
    assert pg.evaluate(payload("Write", other, content="SSN 123-45-6789"), vault)[0] == 0
    (vault / ".claude").mkdir()
    assert pg.evaluate(payload("Write", vault / ".claude/skill.md", content="SSN 123-45-6789"), vault)[0] == 0
    assert pg.evaluate(payload("Write", vault / "tests/t.py", content="SSN 123-45-6789"), vault)[0] == 0


def test_edit_adding_phi_blocks(vault):
    note = vault / "daily/2026-09-22.md"
    note.write_text("## Notes\n- nothing yet\n")
    code, _ = pg.evaluate(payload("Edit", note, old_string="- nothing yet",
                                  new_string="- call (555) 123-4567"), vault)
    assert code == 2


def test_edit_elsewhere_ignores_existing_hand_edit(vault):
    note = vault / "daily/2026-09-22.md"
    note.write_text("## Notes\n- hand-typed MRN 00123456\n- todo\n")
    assert pg.evaluate(payload("Edit", note, old_string="- todo", new_string="- done"), vault)[0] == 0


def test_edit_tagging_existing_text_passes(vault):
    note = vault / "daily/2026-09-22.md"
    note.write_text("## Notes\n- MRN 00123456 and MRN 00999999\n")
    edit = payload("MultiEdit", note, edits=[
        {"old_string": "## Notes", "new_string": FLAGGED + "## Notes"},
        {"old_string": "00123456", "new_string": span("00123456", "mrn")},
    ])
    assert pg.evaluate(edit, vault)[0] == 0


def test_hook_subprocess_exit_code(tmp_path):
    """End to end through stdin, against the real vault path (file is never written)."""
    target = ROOT / "daily" / "1999-01-01-hook-test.md"
    data = payload("Write", target, content="Patient DOB 03/04/1980, SSN 123-45-6789\n")
    run = subprocess.run([sys.executable, str(HOOKS / "phi_guard.py")],
                         input=json.dumps(data), capture_output=True, text=True)
    assert run.returncode == 2
    assert "PII guard: blocked" in run.stderr
    ok = payload("Write", target, content="Met [[people/sarah-chen|Sarah Chen]] on 2026-09-22.\n")
    run = subprocess.run([sys.executable, str(HOOKS / "phi_guard.py")],
                         input=json.dumps(ok), capture_output=True, text=True)
    assert run.returncode == 0, run.stderr


def test_hook_fails_closed_on_bad_input():
    run = subprocess.run([sys.executable, str(HOOKS / "phi_guard.py")],
                         input="not json", capture_output=True, text=True)
    assert run.returncode == 2


# --- bash guard -------------------------------------------------------------------

def bash(command, cwd=ROOT):
    return bash_guard.evaluate({"tool_name": "Bash", "cwd": str(cwd),
                                "tool_input": {"command": command}}, ROOT)[0]


@pytest.mark.parametrize("command", [
    "cat > daily/2026-09-22.md <<'EOF'\nMRN 00123456\nEOF",
    "echo '- [ ] thing' >> todo.md",
    "sed -i '' 's/a/b/' people/sarah-chen.md",
    "echo hi | tee -a topics/ed.md",
    "cp /tmp/x.md daily/2026-09-22.md",
    "python3 - <<'EOF'\nopen('todo.md', 'a').write('x')\nEOF",
    "python3 -c \"open('daily/2026-09-22.md', 'w').write('x')\"",
    "python3 -c \"open('todo.md', mode='r+').write('x')\"",
    "python3 -c \"open('archive/todo/2026-09.md', 'ab').write(b'x')\"",
    "python3 -c \"from pathlib import Path; Path('people/x.md').open('w').write('x')\"",
    "python3 -c \"from pathlib import Path; Path('todo.md').write_text('x')\"",
])
def test_bash_guard_blocks_note_writes(command):
    assert bash(command) == 2


def test_bash_guard_blocks_absolute_path_from_elsewhere(tmp_path):
    assert bash(f"echo x > {ROOT}/todo.md", cwd=tmp_path) == 2
    assert bash("cd ~/work-brain && echo x > todo.md", cwd=tmp_path) == 2


@pytest.mark.parametrize("command", [
    "git add -A && git commit -m 'log 2026-09-22: 3 people, 2 todos'",
    "grep -rniE 'ED|emergency' daily/ topics/ projects/",
    "cat todo.md && ls daily | tail -5",
    "date +%F",
    ".venv/bin/python -m pytest -q 2>&1 | tail -5",
    "python3 .claude/hooks/phi_guard.py --check",
    "python3 .claude/hooks/phi_index.py > /dev/null",
    "git revert --no-edit HEAD",
    # Reads whose path starts with a or w used to look like an 'a'/'w' mode.
    "python3 - <<'EOF'\nprint(open('archive/logs/2026-09.md').read())\nEOF",
    "python3 -c \"print(open('weekly.md', encoding='utf-8').read())\"",
    "python3 -c \"print(open('todo.md', 'rb').read())\"",
    "python3 -c \"from pathlib import Path; print(Path('archive/todo/2026-09.md').open().read())\"",
])
def test_bash_guard_allows_reads_and_git(command):
    assert bash(command) == 0


def test_bash_guard_ignores_other_folders(tmp_path):
    assert bash("echo x > notes.md", cwd=tmp_path) == 0


# --- index and repo docs --------------------------------------------------------------

def test_index_lists_files_without_values(vault):
    (vault / "daily/2026-09-22.md").write_text(FLAGGED + f"MRN {span('00123456', 'mrn')}\n")
    (vault / "daily/2026-09-23.md").write_text("call (555) 123-4567\n")
    text = phi_index.build(vault)
    assert "[[daily/2026-09-22]] | 1 | mrn ×1 | 5 |" in text
    assert "[[daily/2026-09-23]] line 1: untagged phone number" in text
    assert "00123456" not in text and "123-4567" not in text
    assert pg.find_untagged(text, set()) == []


def test_every_note_in_the_vault_passes():
    """README.md, CLAUDE.md, the seed notes and phi-index.md all pass the guard."""
    known = pg.known_names(ROOT)
    notes = list(pg.iter_notes(ROOT))
    assert {"README.md", "CLAUDE.md"} <= {p.name for p in notes}
    for path in notes:
        text = path.read_text(encoding="utf-8")
        assert pg.find_untagged(text, known) == [], path
        assert pg.frontmatter_problems(text) == [], path
