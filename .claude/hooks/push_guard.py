#!/usr/bin/env python3
"""Pre-push PII/PHI guard for the work-brain backup remote.

Personal data and secrets must never leave this laptop: once pushed, they're out of your
control, and git history keeps them even after a note changes. Called from
.claude/githooks/pre-push as `push_guard.py <remote>` with git's ref lines on stdin.
It checks every note added or changed in every commit being pushed (not only the
tip, since history keeps whatever a commit once held) and refuses the push if any
version of a note:

- has PHI spans or `phi: true` in its frontmatter (flagged PHI stays local), or
- has untagged PII-like text or a span/frontmatter problem (same detectors as
  phi_guard.py, with the settings in brain.config.json; improve those to fix false positives).

Output names commits, paths, line numbers and detector kinds, never note text.
Fails closed: a guard error refuses the push.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import phi_guard as pg  # noqa: E402

ZERO = "0" * 40


def git(repo: Path, *args: str, data: bytes = b"") -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], input=data,
                          capture_output=True, check=True).stdout


def commits_to_push(repo: Path, remote: str, ref_lines: Iterable[str]) -> List[str]:
    commits: List[str] = []
    for line in ref_lines:
        parts = line.split()
        if len(parts) != 4 or parts[1] == ZERO:
            continue  # blank line or branch deletion
        out = git(repo, "rev-list", "--reverse", parts[1], "--not", f"--remotes={remote}").decode()
        commits += [c for c in out.split() if c not in commits]
    return commits


def changed_notes(repo: Path, commit: str) -> List[str]:
    out = git(repo, "diff-tree", "--root", "-m", "--no-commit-id", "-r", "--name-only",
              "--diff-filter=AMRC", "-z", commit).decode("utf-8", "replace")
    root = repo.resolve()
    return sorted({p for p in out.split("\0") if p and pg.is_note(root / p, root)
                   and p.split("/")[0] not in pg.LOCAL_ONLY_DIRS})


def read_blobs(repo: Path, specs: List[str]) -> Dict[str, str]:
    """`commit:path` -> text, read in one `git cat-file --batch` call."""
    if not specs:
        return {}
    out = git(repo, "cat-file", "--batch", data="".join(s + "\n" for s in specs).encode())
    blobs, pos = {}, 0
    for spec in specs:
        end = out.index(b"\n", pos)
        header = out[pos:end].split()
        pos = end + 1
        if len(header) < 3 or header[1] != b"blob":
            continue
        size = int(header[2])
        blobs[spec] = out[pos:pos + size].decode("utf-8", "replace")
        pos += size + 1
    return blobs


def known_names_at(repo: Path, commit: str) -> Set[str]:
    """Coworkers with a people/ page at that commit, like pg.known_names() (slug and H1)."""
    out = git(repo, "ls-tree", "--name-only", "-z", commit, "people/").decode("utf-8", "replace")
    paths = [p for p in out.split("\0") if p.endswith(".md")]
    names: Set[str] = set()
    for spec, text in read_blobs(repo, [f"{commit}:{p}" for p in paths]).items():
        names |= pg.page_names(Path(spec.split(":", 1)[1]).stem, text)
    return names


def problems(text: str, known: Set[str], cfg: "pg.Settings | None" = None) -> List[Tuple[int, str]]:
    """(line, reason) for one note version; line 0 means the whole note."""
    out: List[Tuple[int, str]] = []
    if pg.parse_spans(text).types or pg.phi_frontmatter(text)[0]:
        out.append((0, "PII-flagged note (spans or `phi: true`); flagged personal data never leaves this laptop"))
    out += [(f.line, f"untagged {pg.KIND_LABEL[f.kind]}") for f in pg.find_untagged(text, known, cfg)]
    out += [(0, p) for p in pg.frontmatter_problems(text)]
    return out


def evaluate(repo: Path, remote: str, ref_lines: Iterable[str]) -> List[str]:
    commits = commits_to_push(repo, remote, ref_lines)
    if not commits:
        return []
    known = known_names_at(repo, commits[-1])
    cfg = pg.settings(repo)  # the working tree's config: settings are the owner's, not history's
    specs = [f"{c}:{p}" for c in commits for p in changed_notes(repo, c)]
    report = []
    for spec, text in read_blobs(repo, specs).items():
        commit, path = spec.split(":", 1)
        for line, reason in problems(text, known, cfg):
            where = f"{path}:{line}" if line else path
            report.append(f"  {commit[:8]} {where}: {reason}")
    return report


def main(argv: List[str]) -> int:
    remote = argv[1] if len(argv) > 1 else "origin"
    try:
        repo = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True,
                                   text=True, check=True).stdout.strip())
        report = evaluate(repo, remote, sys.stdin.read().splitlines())
    except Exception as e:  # fail closed: a broken guard must not let a push through
        print(f"Push guard error ({type(e).__name__}: {e}); push refused. Run tests/ to debug.",
              file=sys.stderr)
        return 1
    if report:
        print("Push guard: push refused. No personal data or secrets may leave this laptop. Found:",
              file=sys.stderr)
        print("\n".join(report), file=sys.stderr)
        print("False positive? Improve the detectors in phi_guard.py (with a test). Real PII that "
              "was committed has to be purged from history before the backup can push again.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
