"""Tests for the pre-push PHI guard and the private/ exclusion.

Run: .venv/bin/python -m pytest -q
All PHI-looking values here are fabricated.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
sys.path.insert(0, str(HOOKS))

import phi_guard as pg  # noqa: E402
import phi_index  # noqa: E402

FLAGGED = "---\nphi: true\ntags: [phi]\n---\n"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@acme.example",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@acme.example"}


def span(value, typ):
    return f'<span class="phi" data-phi="{typ}">{value}</span>'


def run(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], env=ENV, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    """A vault repo wired to the real pre-push hook, with an empty bare remote."""
    remote, work = tmp_path / "remote.git", tmp_path / "vault"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    run(work, "config", "core.hooksPath", str(ROOT / ".claude" / "githooks"))
    run(work, "config", "commit.gpgsign", "false")
    run(work, "remote", "add", "origin", str(remote))
    (work / "daily").mkdir()
    (work / "people").mkdir()
    (work / "people" / "sarah-chen.md").write_text("# Sarah Chen\n")
    return work


def commit(repo, files, msg="c"):
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    run(repo, "add", "-A")
    # --no-verify: the real pre-commit would check the real vault, not this one.
    assert run(repo, "commit", "-q", "--no-verify", "-m", msg).returncode == 0


def push(repo):
    return run(repo, "push", "-q", "origin", "main")


def test_clean_notes_push(repo):
    commit(repo, {"daily/2026-09-22.md": "Met [[people/sarah-chen|Sarah Chen]] on 2026-09-22.\n"})
    result = push(repo)
    assert result.returncode == 0, result.stderr
    commit(repo, {"todo.md": "- [ ] thing — me — none — P3\n"})
    assert push(repo).returncode == 0


def test_coworker_h1_spelling_is_known(repo):
    """A coworker named by their page's H1 ("Justin McKelvy", not the slug's "Mckelvy") pushes."""
    commit(repo, {"people/justin-mckelvy.md": "# Justin McKelvy\n",
                  "daily/2026-09-22.md": "Justin McKelvy owns the patient timeline view.\n"})
    result = push(repo)
    assert result.returncode == 0, result.stderr


def test_flagged_phi_refused_without_printing_values(repo):
    commit(repo, {"daily/2026-09-22.md": FLAGGED + f"MRN {span('00123456', 'mrn')}\n"})
    result = push(repo)
    assert result.returncode != 0
    assert "daily/2026-09-22.md: PII-flagged note" in result.stderr
    assert "00123456" not in result.stderr


def test_untagged_phi_refused(repo):
    commit(repo, {"daily/2026-09-22.md": "call back at (555) 123-4567\n"})
    result = push(repo)
    assert result.returncode != 0
    assert "daily/2026-09-22.md:1: untagged phone number" in result.stderr
    assert "123-4567" not in result.stderr


def test_phi_removed_later_is_still_refused(repo):
    commit(repo, {"daily/2026-09-22.md": "SSN 123-45-6789\n"}, "add")
    commit(repo, {"daily/2026-09-22.md": "nothing here\n"}, "clean")
    assert push(repo).returncode != 0


def test_only_new_commits_are_checked(repo):
    commit(repo, {"daily/2026-09-22.md": "fine\n"})
    assert push(repo).returncode == 0
    commit(repo, {"daily/2026-09-23.md": "SSN 123-45-6789\n"})
    result = push(repo)
    assert result.returncode != 0
    assert "2026-09-22" not in result.stderr


def test_not_phi_marker_and_code_paths_pass(repo):
    commit(repo, {"daily/2026-09-22.md": "ticket 12345678 <!-- not-phi -->\n",
                  ".claude/skills/x.md": "SSN 123-45-6789\n",
                  "tests/t.py": "SSN = '123-45-6789'\n"})
    result = push(repo)
    assert result.returncode == 0, result.stderr


def test_guard_fails_closed(tmp_path):
    result = subprocess.run([sys.executable, str(HOOKS / "push_guard.py"), "origin"], cwd=tmp_path,
                            input="refs/heads/main abc refs/heads/main def\n", capture_output=True, text=True)
    assert result.returncode == 1 and "push refused" in result.stderr


# --- private/ ---------------------------------------------------------------------

def test_private_skipped_by_index_and_check(tmp_path):
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "scratch.md").write_text("SSN 123-45-6789\n")
    (tmp_path / "daily").mkdir()
    (tmp_path / "daily" / "2026-09-22.md").write_text("fine\n")
    assert [p.name for p in pg.iter_notes(tmp_path)] == ["2026-09-22.md"]
    assert "scratch" not in phi_index.build(tmp_path)
    assert pg.check([], tmp_path) == 0


def test_private_writes_still_checked(tmp_path):
    target = tmp_path / "private" / "scratch.md"
    data = {"tool_name": "Write", "cwd": str(tmp_path),
            "tool_input": {"file_path": str(target), "content": "SSN 123-45-6789\n"}}
    assert pg.evaluate(data, tmp_path)[0] == 2


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="vault isn't a git repo yet (run `git init` first)")
def test_private_is_gitignored():
    result = subprocess.run(["git", "-C", str(ROOT), "check-ignore", "-q", "private/x.md"])
    assert result.returncode == 0


def test_fresh_template_end_to_end(tmp_path):
    """A new user's setup, from the README: copy, init, hooks, config, commit, push. Then the
    real pre-commit and pre-push hooks (this copy's own) refuse PII, the directory export, and
    a push whose history holds PII that was committed with --no-verify."""
    import shutil
    vault, remote = tmp_path / "wb", tmp_path / "remote.git"
    shutil.copytree(ROOT, vault, ignore=shutil.ignore_patterns(
        ".git", ".venv", "__pycache__", ".pytest_cache", "daily", "people", "projects", "topics",
        "dev-tools", "brain.config.json", "directory.*", "private"))
    for d in ("daily", "people"):
        (vault / d).mkdir()
    shutil.copy(vault / "brain.config.example.json", vault / "brain.config.json")
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git = lambda *a: run(vault, *a)  # noqa: E731
    git("init", "-q", "-b", "main")
    git("config", "core.hooksPath", ".claude/githooks")
    git("config", "commit.gpgsign", "false")
    git("remote", "add", "origin", str(remote))
    note = vault / "daily" / "2026-12-02.md"
    clean = "---\ndate: 2026-12-02\ntype: daily\n---\n# 2026-12-02\n## Notes\n- Met Sarah about SSO.\n"

    note.write_text(clean)
    git("add", "-A")
    r = git("commit", "-q", "-m", "first")
    assert r.returncode == 0, r.stdout + r.stderr
    assert git("push", "-q", "-u", "origin", "main").returncode == 0

    note.write_text(clean + "- the student Jane Doe asked for an extension\n")
    git("add", "-A")
    assert git("commit", "-q", "-m", "pii").returncode != 0  # pre-commit refuses
    note.write_text(clean)
    git("add", "-A")

    (vault / "directory.tsv").write_text("first_name\tlast_name\nSarah\tChen\n")
    assert git("check-ignore", "-q", "directory.tsv").returncode == 0
    git("add", "-f", "directory.tsv")
    assert git("commit", "-q", "-m", "dir").returncode != 0  # even force-added
    git("rm", "-q", "--cached", "directory.tsv")

    note.write_text(clean + "- card 4111 1111 1111 1111\n")
    git("add", "-A")
    assert git("commit", "-q", "--no-verify", "-m", "bypassed").returncode == 0
    r = git("push", "-q", "origin", "main")
    assert r.returncode != 0 and "payment card" in r.stderr and "4111" not in r.stderr


@pytest.mark.parametrize("name, cfg", [
    ("directory.tsv", None),
    ("people.csv", '{"directory": {"file": "people.csv"}}'),  # a custom name, not in .gitignore
])
def test_directory_export_is_never_committed(tmp_path, name, cfg):
    run(tmp_path, "init", "-q", "-b", "main")
    if cfg:
        (tmp_path / "brain.config.json").write_text(cfg)
    (tmp_path / name).write_text("first_name\tlast_name\nSarah\tChen\n")
    run(tmp_path, "add", name)
    assert pg.staged_directory(tmp_path) == 1
    run(tmp_path, "rm", "-q", "--cached", name)  # works before the first commit, unlike restore
    assert pg.staged_directory(tmp_path) == 0
