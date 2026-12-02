# Work Brain

A personal knowledge base for your job (or school, or any long-running work), written by [Claude Code](https://claude.com/claude-code) and read in [Obsidian](https://obsidian.md).

You dump what happened — typed, pasted or dictated, as messy as you like — and Claude files it: a clean daily note, pages for the people, projects and topics involved, a running todo list, a glossary of your field's jargon, and a git commit. Over a few weeks it becomes a searchable memory of who you work with, what was decided, what you owe whom, and who knows what.

Everything is plain Markdown in a folder on your laptop. A built-in **PII guard** keeps personal data and secrets out of your notes, and out of your backup.

```
/log  Standup ran long. Sarah wants the auth migration done by Friday,
      and I owe Dev the load-test numbers. Learned that "BFF" here means
      backend-for-frontend, not best friend.
```
→ `daily/2026-12-02.md` updated, `people/sarah-chen.md` and `projects/auth-migration.md` created, two todos added (one due 2026-12-05), "BFF" added to the glossary, committed and backed up.

## What you get

| Command | When | What it does |
|---|---|---|
| `/log` | After a meeting, or anytime | Turns a brain-dump into today's daily note; creates or updates people, project and topic pages; adds todos; adds new terms to the glossary; optionally syncs your GitHub PRs; commits and backs up. |
| `/transcript` | After a recorded meeting | Takes a transcript (a file, a URL, or pasted text), keeps only what matters — decisions, action items, open questions, who owns what, new terms — drops the small talk, and files it like `/log`. |
| `/today` | Morning | A prioritized plan from your todos, recent notes and open threads ("I owe Sarah the rules doc since Tuesday"), plus your open PRs if PR sync is on. Read-only. |
| `/draft` | Before messaging someone | A chat message or email in a tone that fits the person and your shared history. Writes no files. |
| `/who-knows` | Starting something new | Who comes up most with a topic in your notes, with sources and a suggested first message. Gets good after a few weeks. |

Slash commands are optional: plain English works too ("log this: …", "who should I ask about SSO?"). Ask Claude what a term means and it adds the term to the glossary.

## The PII guard

Your notes will be about people. They must not be about **private** people — customers, clients, students, applicants, patients — and they must never hold secrets. The guard enforces that at three points:

1. **When Claude writes a note:** a hook blocks the write if it would add personal-data-like text.
2. **At every commit:** a pre-commit check scans every note, including your own edits in Obsidian.
3. **Before every push:** a pre-push guard checks every version of every note in the commits being pushed (git history keeps what a commit once held), and refuses the push if it finds anything.

It looks for: SSNs, phone numbers, emails outside your work domains, payment card numbers (checksum-verified), passport / license / student / employee IDs, API keys and private keys, birth dates, street addresses, long account-style numbers, and names or numbers next to words like *member*, *student* or *applicant*. In **healthcare mode** (on by default, because the cost of a miss is highest there) it also watches *patient*, *pt*, MRNs and encounter IDs, so it doubles as a PHI guard.

Claude handles this for you: it writes cases abstractly ("a customer whose refund failed twice"), tells you what it left out (never the values), and asks you about anything ambiguous. The guard is strict on purpose, so it occasionally flags ordinary work text, like a non-ISO date. A flag means "look at this", not "you did something wrong". Fix false positives by improving the detector (Claude will offer, with a test). Don't work around it.

Coworkers' names and work context are fine. That's the point of the tool.

> The guard is a safety net, not a compliance product. It can't recognize a bare name in a sentence, and no regex catches everything. Your employer's or school's data policies still apply: check them before keeping work notes, and before choosing where to back them up.

## Setup

About 20 minutes. You need macOS or Linux, [Claude Code](https://claude.com/claude-code), `git` and Python 3.9 or newer (`python3 --version`). Everything else is optional.

### 1. Get your own copy

Click **Use this template** → **Create a new repository** on GitHub, and make it **Private**. Your notes go in this repo, so don't fork it publicly, and never make it public later.

```sh
git clone git@github.com:<you>/work-brain.git ~/work-brain
cd ~/work-brain
git config core.hooksPath .claude/githooks   # turns on the commit and push guards
```

The `core.hooksPath` line matters: without it, the commit and push checks don't run.

<details><summary>Rather not use GitHub? Local-only, or another host</summary>

Download the repo as a zip and unzip it to `~/work-brain`, then run `git init -b main` and the `git config core.hooksPath` line above. Everything works without a remote: `/log` commits locally and skips the backup. To back up somewhere else (GitLab, a self-hosted server, an encrypted drive), add it as `origin`. It must be **private**.
</details>

Keep the folder out of synced folders like iCloud Drive, Dropbox and OneDrive.

### 2. Create your config

```sh
cp brain.config.example.json brain.config.json
```

Then edit `brain.config.json`:

```json
{
  "owner": {
    "name": "Your Name",
    "role": "Software Engineer",
    "team": "Platform",
    "organization": "Example Co"
  },
  "work_email_domains": ["example.com"],
  "guard": { "healthcare": true },
  "directory": { "file": "directory.tsv", "priority_titles": ["Platform"] },
  "github": { "pr_sync": true, "login_suffix": "" }
}
```

| Setting | What it does |
|---|---|
| `owner` | Who you are. Claude reads it so "my team" and "I" in a dump mean something. Students: put your program in `role` and your school in `organization`. |
| `work_email_domains` | Email domains that belong to your organization (`["example.com", "example.io"]`). Coworkers' work emails at these domains aren't flagged; every other email is. Subdomains count (`eu.example.com`). Leave it `[]` to flag every email. |
| `guard.healthcare` | `true` (the default) adds the patient, member and MRN rules. Set it to `false` if you don't work with health data. The general PII rules stay on either way. |
| `directory.file` | Optional. The file name of your people-directory export (see below). |
| `directory.priority_titles` | Optional. Words in job titles to list first when a name is ambiguous: usually your team's name. |
| `github.pr_sync` | `true` to have `/log` and `/today` track your GitHub PRs through the `gh` CLI. `false` to skip it entirely. |
| `github.login_suffix` | Only for enterprise-managed GitHub accounts named `<email user>_<suffix>`, such as `jdoe_acme`: put `"_acme"`. Leave it `""` otherwise. |

If `brain.config.json` is missing or broken, everything still works with strict defaults (no work domains, healthcare rules on, no directory). Claude asks who you are and reminds you to fill it in.

`brain.config.json` gets committed to **your private repo**, so your settings travel with your notes. If you'd rather keep even your name off the remote, add `brain.config.json` to `.gitignore`.

### 3. Install the rest

```sh
brew install --cask obsidian   # or download from obsidian.md
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest -q  # all pass; about a dozen skip until you have notes
```

Optional, for PR sync: `brew install gh && gh auth login`.

### 4. Open it in Obsidian

Obsidian → **Open folder as vault** → `~/work-brain`. The `phi` CSS snippet is already on (Settings → Appearance → CSS snippets). It highlights anything quarantined as personal data in red, so a mistake can't hide.

Use Obsidian for **reading**: someone's page before a 1:1, the graph view, the backlinks pane (a person's or project's full history). Let Claude do the writing, so the guard and the links always run. Small hand fixes are fine; Claude re-reads a file before changing it and never overwrites your edits.

### 5. Add a `brain` alias

```sh
echo "alias brain='cd ~/work-brain && claude'" >> ~/.zshrc   # or ~/.bashrc
source ~/.zshrc
```

Always start Claude with `brain`, from inside the vault folder. The guard hooks are project-level, so they only run when Claude starts there. The commit and push checks run either way.

### 6. First commit

```sh
brain
```

Then try: `/log Set up my work brain today.` Claude writes `daily/<today>.md`, commits, and pushes to your private repo (or skips the push if you have no remote).

## People directory (optional)

If you can export your organization's people list (an HR or directory export, an org-chart CSV, a class roster), save it in the vault folder. When you mention someone Claude doesn't know yet, it looks them up there for the right spelling, title and location, instead of asking you. Dictated misspellings ("Sara Chenn") still match.

- **Format:** `.tsv`, `.txt` (tab-separated) or `.csv`, with a header row. Columns are matched by name, in any order: `first_name`, `last_name` (or one `name` column), `title`, `location`, `email`.
- **Name:** `directory.tsv`, or set `directory.file` in `brain.config.json`.
- **Privacy:** it's coworkers' names and emails, so it never gets committed. The default names are gitignored, and the pre-commit hook refuses any commit that includes the configured file, whatever it's called.

```
first_name	last_name	title	location	email
Sarah	Chen	Staff Engineer - Platform	Remote	schen@example.com
```

Without a directory, Claude simply asks you about names it can't place.

## PR sync (optional)

With `github.pr_sync` on and the `gh` CLI logged in, every `/log` checks GitHub, read-only, for your PRs since the last sync: approvals, change requests, comments, merges, and PRs where you're asked to review by name. It turns them into todo and people-page updates, and writes a `**PR sync** (through …)` marker in the daily note where the next sync starts. `/today` adds a snapshot of your open PRs. Titles and states only: PR bodies and comment text are never copied into notes.

No GitHub, or `gh` isn't set up? Set `"pr_sync": false`. Leaving it on without `gh` just shows a ⚠️ in the report.

## Transcripts

`/transcript` takes:
- **A file:** `.txt`, `.md`, `.vtt`, `.srt`, `.docx` or `.pdf`. Exports from Zoom, Teams, Google Meet, Otter, Fireflies and similar tools all work.
  ```
  /transcript ~/Downloads/weekly-sync.vtt
  ```
- **A URL**, if the page is readable without signing in (a public doc, an "anyone with the link" share, a raw text file). For private docs (most Google Docs, SharePoint, Notion and Confluence pages), download or export the transcript first (File → Download → .txt or .docx) and give Claude the file.
- **Pasted text:** `/transcript`, then paste.

Claude keeps only what's worth finding later (about 5–15 insights per meeting hour), drops the rest, and tells you what it dropped so you can ask for anything back. The raw transcript is never saved in the vault. Keep downloaded transcripts outside the vault folder: they often contain personal data.

## A day with it

- **Morning:** `brain`, then `/today`.
- **After each meeting:** `/log` and dump (macOS dictation: press Fn twice), or `/transcript <file>`.
- **Before a 1:1:** open their page in Obsidian, or ask "what's open with Sarah?"
- **Before messaging someone:** `/draft Sarah follow up on the rollout date slack`.
- **End of day:** one more `/log` for anything you haven't captured.

Tips:
- Keep one Claude Code session open all day in a terminal tab.
- If a log files something wrong, say "revert the last log".
- When Claude asks about a name, answer once. The aliases it saves ("Jon" for someone spelled "Jhon") make dictation work better over time.

## Layout

```
daily/             one note per day; the only place history is written
people/            one page per coworker: role, style, open threads
projects/          goal, stakeholders, dated decisions, open questions
topics/            a summary of what you know
dev-tools/         a how-to page per tool you use (setup, commands, gotchas)
reference/         external docs kept as-is (an onboarding doc, a handbook)
archive/           past months' done todos
todo.md            one running task list
glossary.md        your field's terms and acronyms
people-who-know.md generated: who comes up with each topic and project
phi-index.md       generated: where quarantined personal data is (should be empty)
brain.config.json  your settings
.claude/           skills, guard hooks, the brain CLI, settings
tests/             tests for the hooks and the CLI
```

**History lives in the daily notes.** People, project and topic pages hold only current state, so they stay short as the brain grows. To see the history, open a page and look at Obsidian's backlinks pane, or run `python3 .claude/tools/brain.py history <name>`.

## Brain CLI

The skills start with a read-only script instead of reading whole files, which saves tokens. You can run it yourself:

```sh
python3 .claude/tools/brain.py today                 # ranked todos, open threads, stale/overdue flags
python3 .claude/tools/brain.py who sso "single sign-on"   # who knows about a topic
python3 .claude/tools/brain.py context Sarah         # a page's open threads/questions and latest mentions
python3 .claude/tools/brain.py history Sarah --limit 20   # a page's history, from the daily notes
python3 .claude/tools/brain.py resolve Kyle Sarah    # which page a name means
python3 .claude/tools/brain.py directory "Sara Chen" # look a name up in your directory export
python3 .claude/tools/brain.py prs                   # PR changes since the last sync (if enabled)
```

It never writes notes, and it prints quarantined values as `[PHI:type]`, never the values themselves. Claude can run it without a permission prompt (the allowlist entry is in `.claude/settings.json`).

## If something goes wrong

- **The guard blocks a write or a commit:** read the message. Real personal data gets reworded. A false positive (a date, an ID) gets a detector fix with a test, or, only if you approve it, a `<!-- not-phi -->` marker on that one line. A coworker's work email being flagged means their domain belongs in `work_email_domains`.
- **Personal data or a secret got committed:** tell Claude, and it walks you through purging it from git history (the steps are in `CLAUDE.md`). If it reached your remote, the purge includes a force-push, and you should ask your host to clear cached commits. **Rotate any committed secret**, whatever else you do.
- **Tests fail after you change a hook:** `.venv/bin/python -m pytest -q`, then fix the hook, not the test.

## Customizing

`CLAUDE.md` holds every convention Claude follows: page templates, the todo format, linking rules and the guard's rules. The skills live in `.claude/skills/<name>/SKILL.md`. Edit either to fit how you work, or ask Claude to ("make /today show at most 5 items"). When you change a skill, update this README to match.

## License

MIT. See [LICENSE](LICENSE).
