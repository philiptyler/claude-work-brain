# Work Brain: conventions

A personal work knowledge base. Claude writes these notes from the owner's brain-dumps; the owner reads them in Obsidian. The skills in `.claude/skills/` (log, transcript, today, draft, who-knows) follow these rules.

**About the owner:** read `brain.config.json` at the vault root. `owner` has their name, role, team and organization; use them for context (who "I" am in a dump, who "my team" is). If the file is missing or a value is still a placeholder (`Your Name`, `example.com`), ask the owner once and suggest they fill it in (see `README.md`). "The owner" below means that person.

## Personal data rule: not allowed

No personal data (PII) goes into this vault: not in daily notes, pages, `todo.md`, the glossary, archives, drafts or commits. The repo is backed up to a git remote, and personal data about people who aren't part of the work (customers, clients, students, patients, members, applicants) doesn't belong on someone else's server or in a notebook. Secrets (API keys, tokens, passwords, private keys) don't either. The owner and Claude both work to keep it out; the hooks below are a safety net for mistakes, not permission.

- **Personal data** is anything that identifies a private person who isn't a coworker in their work role: names of customers, clients, students, applicants, patients or members; account, customer, order, policy, student or medical record numbers; government IDs (SSNs, passports, driver's licenses, tax IDs); payment card numbers; birth dates; personal phone numbers and emails; home addresses; and case details specific enough to point at one person. Judge it yourself, not only by what the hook catches: regex can't recognize a bare name in prose.
- **Healthcare** (`guard.healthcare` in `brain.config.json`, on by default): PHI — anything that could identify a patient, member, guarantor or their encounter — counts too, and the guard watches for patient and member keywords, MRNs and encounter IDs. The owner can turn these rules off if they don't work in healthcare; the general rules stay on.
- **Not personal data:** coworker names, roles and work emails (domains listed in `work_email_domains`), customers' staff acting in their work roles, and work context. Never treat them as PII.
- **When a dump or transcript contains personal data, don't record it.** Write abstract wording instead ("a customer whose refund failed twice"). If a specific case has to be found again, point to where it already lives in an approved system (the ticket, the CRM record, the meeting) and never copy its identifiers. If the abstract version loses something the owner needs, ask them; the identifier still stays out.
- **Report what you left out**, without values: "left out a customer name and an account number from the 10:00 meeting notes". Then the owner knows the source had personal data and can check the wording.
- **Secrets:** never write one. Name it instead (the vault or Secrets Manager path, the env var, the key file name). If one was ever committed, tell the owner to rotate it; removing it from the note isn't enough.
- Non-ISO work dates in a dump ("Friday", "9/24") get converted to YYYY-MM-DD. They aren't PII.
- **False positives:** the detector is strict on purpose, so it flags some work text (ticket numbers, IDs of code objects, dates). Rewrite the text if that's natural (dates go to ISO). Otherwise ask the owner, and propose a detector fix with a test, or a `<!-- not-phi -->` marker at the end of that one line. Add the marker only after the owner explicitly approves that specific line in chat; never add it on your own, and never to get past a blocked write. A coworker's work email flagged as outside email means their domain belongs in `work_email_domains`. **Never wrap a false positive in a PHI span**: a span means "this is personal data", and it blocks the push.
- **Quarantine, if personal data is found in a note** (a hand edit, a mistake, or text the detectors missed): wrap each value in `<span class="phi" data-phi="TYPE">value</span>` and add `phi: true` and `phi` in `tags` to the frontmatter:
  ```yaml
  ---
  phi: true
  tags: [phi]
  ---
  ```
  TYPE is one of `name`, `mrn`, `ssn`, `dob`, `phone`, `email`, `address`, `id`, `date`, `card`, `secret`, `other`. (The markup says "phi" for history; it covers all personal data.) Tag the value itself, one span per line. This keeps it visible and blocks the push. Then tell the owner right away and, with their OK, replace it with abstract wording (removing the spans and the flag) and purge it from history (below). A span is a temporary state to fix, never storage.
- Write and edit notes only with the Write/Edit tools so the hook sees every change. Shell writes to notes are blocked.

### Enforcement
- `.claude/hooks/phi_guard.py` is a PreToolUse hook on Write|Edit|MultiEdit. It exits 2 (blocked) when a write to a `.md` note would add personal-data-like text outside a span, or when spans and frontmatter disagree. Detectors: SSNs, phone numbers, emails outside `work_email_domains`, runs of 7+ digits, account/member-style IDs, payment card numbers (grouped, Luhn-checked), labeled government and institutional IDs (passport, license, student/employee ID), API keys and private keys, non-ISO dates, birth dates, person keywords (member, student, applicant; plus patient and MRN in healthcare mode) next to a name or number, street addresses and PO boxes. Long numbers inside URLs are allowed (PR, dashboard and ticket links). Untagged text already in a file (from a hand edit) doesn't block an edit, but the edit can't add more.
- `.claude/hooks/bash_guard.py` is a PreToolUse hook on Bash that blocks shell commands writing into notes.
- `.claude/hooks/phi_index.py` runs after every note write and before every commit. It regenerates `phi-index.md`: which notes hold quarantined personal data (links, types, line numbers, never values) and anything that needs attention. It should always list no notes.
- `.claude/hooks/people_index.py` runs before every commit and regenerates `people-who-know.md` from the daily notes (links, counts and dates only, never note text).
- `.claude/githooks/pre-commit` (wired up with `core.hooksPath`) refreshes the indexes and refuses the commit if any note has untagged personal-data-like text. If it fails: re-read the listed notes, take real personal data out (quarantine it and tell the owner if it can't simply be reworded), ask the owner about anything that looks like a false positive, then commit again.
- `.claude/githooks/pre-push` runs `.claude/hooks/push_guard.py`, which checks every note version in every commit being pushed (history keeps what a commit once held) and refuses the push if any has PHI spans, `phi: true`, untagged personal-data-like text (the same detectors as `phi_guard.py`) or a span problem. It prints commits, paths, lines and kinds, never values, and fails closed. Strict on purpose: fix false positives by improving the detectors in `phi_guard.py`, with a test; real personal data has to be purged before the backup pushes again.
- `private/` is gitignored, for local-only notes. Writes there are still checked, but `phi-index.md` and `--check` skip it.
- Manual check: `python3 .claude/hooks/phi_guard.py --check`. Tests: `.venv/bin/python -m pytest -q`.
- Claude Code hooks here are project-level, so they only run when Claude is started in the vault folder (the `brain` alias). The pre-commit check runs no matter where Claude was started.
- If a hook seems wrong, tell the owner and propose a fix to the hook plus a test. Don't work around it.

### Purging personal data
Git history keeps personal data after a note is edited or deleted. If any was ever committed, tell the owner and recommend a purge. Purge only when the owner asks, and confirm the exact paths first: remove the spans or files, commit, then rewrite history (`git filter-repo --path <file> --invert-paths` if installed, otherwise `git filter-branch --index-filter 'git rm --cached --ignore-unmatch <file>' -- --all`), then `git reflog expire --expire=now --all && git gc --prune=now`. Obsidian's `.trash/` may hold copies too. If it already reached the backup remote, also `git push --force origin main` (the one allowed force-push), and ask the host's support (for GitHub, GitHub Support) to purge cached commits, which stay reachable by SHA. A committed secret must be rotated, whatever else is done.

## Tools
- `.claude/tools/brain.py` (parsers in `brainlib.py`) is a read-only CLI: `today`, `who <terms…>`, `context <name>`, `history <name>` (a page's dated history, built from the daily notes; `--archived` adds frozen logs), `resolve <names…>`, `directory <names…>` (searches the optional people directory, see "Names"), `prs [--since …]` (the owner's GitHub PRs since the last `**PR sync**` marker, through `gh`: one read-only GraphQL call; states, people and times only, never PR or comment text; `/log` step 0b uses it; `prs --open` is `/today`'s snapshot). Run it with `python3 .claude/tools/brain.py …` before reading whole files; it's allowlisted, so no permission prompt.
- PR sync is optional: with `"github": {"pr_sync": false}` in `brain.config.json`, `prs` prints "PR sync is off" and the skills skip it. Without `gh` installed or logged in, it prints a ⚠️ error instead and the log carries on.
- It never writes notes, and it masks each PHI span as `[PHI:TYPE]`. Keep it that way: any new output taken from a note goes through `mask_phi()`.
- Its output is for finding things. It doesn't replace re-reading a file right before an edit.
- Standard library only, Python 3.9+. Tests are in `tests/`.

## Layout
- `daily/YYYY-MM-DD.md`: the cleaned-up dump for each day
- `people/firstname-lastname.md`: one page per coworker
- `projects/<slug>.md`, `topics/<slug>.md`: lowercase-hyphenated slugs
- `dev-tools/<slug>.md`: one page per tool the owner uses at work (a database console, a CLI, a dashboard, a deploy tool…): what it is, setup, access, usage, gotchas. Template below
- `reference/<slug>.md`: external docs stored as-is (an onboarding doc, a team handbook). Not templated and not linked from daily notes, but still checked by the guard.
- `todo.md`: the single running task list
- `glossary.md`: the running glossary of the owner's domain terms and acronyms (see below)
- `archive/todo/YYYY-MM.md`: Done todos from past months, by done date. `archive/logs/` is for frozen page logs, if ever needed. Archives are frozen: never edit them, except that Done todos move into `archive/todo/`.
- `phi-index.md` and `people-who-know.md`: generated, never edit
- `brain.config.json`: the owner's settings (see `README.md`)

## Links and history
- Use Obsidian `[[wikilinks]]` with the folder path: `[[people/sarah-chen|Sarah Chen]]`, `[[projects/checkout-redesign]]`, `[[dev-tools/grafana|Grafana]]`, `[[daily/2026-09-22]]`. Dev tools count like topics everywhere below (links in daily notes, history, `people-who-know.md`).
- **Daily notes are the only place history is written.** Pages hold current state only. Don't append dated log lines to people, project or topic pages, and don't keep "People who know" tables by hand.
- **Links in the daily note are mandatory**, because they are the history. Every bullet or paragraph about a person, project or topic links that page, in the bullet itself or in its parent bullet or `###` heading (sub-bullets inherit their parent's links). `brain.py history <page>` and Obsidian's backlinks pane read history from these links, and `people-who-know.md` counts them. Create the page from the template below the first time someone or something comes up.
- **Touch a page only when its state changes:** a role, team, how we met or communication style learned; an open thread added or closed; a project decision, stakeholder or open question; a topic summary fact; a dev tool's setup, commands, gotchas or follow-ups; a status change. Otherwise the daily-note link is enough.

## Page templates

People (`people/firstname-lastname.md`); fill in "unknown" rather than guessing:
```markdown
---
type: person
aliases: [Sarah]
---
# Sarah Chen
- **Role:** 
- **Directory:** (official title · location, copied from the directory, with the date; leave it out if there's no directory or they aren't in it)
- **Team:** 
- **How we met:** 
- **Communication style:** (preferences the owner mentions: chat vs email, detail level, timing)

## Open threads
- [ ] I owe: send the rules doc (since 2026-09-22) [[daily/2026-09-22]]
- [ ] They owe me: intro to the QA lead (since 2026-09-22) [[daily/2026-09-22]]
```
Close a thread by checking it off and appending `— done YYYY-MM-DD [[daily/…]]`.

Projects (`projects/<slug>.md`):
```markdown
---
type: project
aliases: []
status: active
---
# Project name
## Goal
## Stakeholders
## Decisions
- 2026-09-22 — decision [[daily/2026-09-22]]
## Open questions
## Links
```
Decisions stay dated: they record what was decided, not what happened. Resolve an open question by striking it through (`~~…~~`) and adding the answer with its date and source.

Topics (`topics/<slug>.md`). Put synonyms in `aliases` (Obsidian uses them too, and so does who-knows):
```markdown
---
type: topic
aliases: [SSO, single sign-on, Okta login]
---
# Topic name
## Summary
```
The Summary is the current understanding: rewrite or extend it when something new is learned, rather than appending dated notes. Who knows each topic and project is generated into `people-who-know.md` (by `.claude/hooks/people_index.py`, from the pre-commit hook): mentions are the days a person is linked in a daily-note block about the page. In any table you do write by hand, escape the wikilink pipe as `\|`. Otherwise Obsidian reads it as a column separator, and its table formatter mangles the row.

Dev tools (`dev-tools/<slug>.md`). A how-to page for the owner's future self: commands in fenced `sh` blocks, exact paths, file names and roles in backticks. `status` is `trying`, `in use` or `dropped`. Leave out sections with nothing in them yet:
```markdown
---
type: tool
aliases: [Grafana, dashboards]
status: in use
---
# Tool name (scope, e.g. "prod metrics")
_Started using YYYY-MM-DD_ [[daily/YYYY-MM-DD]]

## What it is
What it does, where it runs, where it's defined and deployed, docs, and who set it up ([[people/…]]).
- **Good at:** …
- **Can't:** … (limits worth knowing before you reach for it)

## Setup
One-time steps, and whether they're done ("already done as of YYYY-MM-DD").

## Access
How to get in or run it, as copy-pasteable commands, then the gotchas specific to my machine.

## Usage
Its pages, commands or modes, one line each, and **where it fits in my work** (numbered: when to reach for it).

## Related tools
Tools it hands off to, with links to their pages or topics.

## Latest findings (as of YYYY-MM-DD)
Optional: a snapshot of what it showed last time. Replace it rather than appending; the dated story goes in the daily note.

## Open follow-ups
Ideas, blockers and doc fixes. Strike through (`~~…~~`) and add the date and source when one resolves. Anything the owner commits to doing also goes in `todo.md`.
```
Like topics, a dev-tool page holds current state: rewrite a section when the setup or commands change, and log the day's use in the daily note. A general environment gotcha found while using a tool also goes in a `topics/local-setup` page (create it from the topic template the first time). No credentials, secrets, tokens or private keys on these pages: name the secret (its vault path, the env var, the key file name), never its value. No personal data either; query text or results copied from a database almost always need abstracting.

Daily notes (`daily/YYYY-MM-DD.md`) have `date` and `type: daily` in the frontmatter (plus the PHI flag only while personal data is quarantined), then the sections `## Summary`, `## Meetings`, `## Decisions`, `## Action Items`, `## Notes`. Logging again the same day merges into the existing sections; don't duplicate headings.

## todo.md
- Format: `- [ ] task — owner — due — priority — source`, for example
  `- [ ] Send rules doc to [[people/sarah-chen|Sarah Chen]] — me — 2026-09-25 — P2 — [[daily/2026-09-22]]`
- Owner is `me` or a person link. Due is an ISO date or `none`. Priority is P1, P2 or P3.
- Never delete items. When one is done, check it off, append `— done YYYY-MM-DD`, and move it to `## Done`.
- **Monthly archive:** `## Done` holds only the current month. When `brain.py today` prints `archive due`, move those items, unchanged, to the end of `archive/todo/YYYY-MM.md` for their done month (create it with `type: archive` frontmatter, a `# Done todos, YYYY-MM` heading and a `## Done` section), in the same change set as the next `/log`. Moving isn't deleting.

## glossary.md
- One `### TERM — expansion` entry per term, kept in alphabetical order under `## Terms`: a plain-language definition, then `- **In our work:**` (how it shows up in the owner's job; skip it if nothing is known yet) and `- **Seen:**` (source links, plus `· Related:` topic or project links).
- **Add terms without asking.** Whenever a new domain term, acronym, internal codename or named program comes up (in a dump, a note, a ticket, or a question the owner asks), add an entry in the same change set. That includes terms Claude explains in chat. Mention the added terms in the report or reply.
- If the term is already there, don't duplicate it: add the new source to `Seen`, and extend `In our work` if something new was learned. If one acronym has two meanings, give each its own entry.
- Say where a definition comes from: coworker-sourced facts get "(per Name)"; anything else is general knowledge, and a source with no note gets `general knowledge (YYYY-MM-DD)`. Don't present guesses as facts; mark them "unconfirmed".
- It's for the owner's field (the business, the industry, the subject they study), not for generic tool names that already have a `dev-tools/` or topic page, and not for people's names.
- Never remove or rewrite an entry unless the owner asks; the owner does the pruning.
- It's not a people/project/topic page, and it doesn't show up in `people-who-know.md`.
- Outside `/log`, commit glossary-only changes as `terms YYYY-MM-DD: add <terms>`.

## Dates
The system's own dates are ISO (YYYY-MM-DD) only. Get today's date from `date +%F`; never assume it.

## Names
Match people against `people/` file names and their `aliases` first (`brain.py resolve`). If that doesn't give one exact page (a first name with no page, a dictated misspelling, a new person), and a people directory is set up (`directory.file` in `brain.config.json`), check it with `python3 .claude/tools/brain.py directory <names…>` before asking the owner. It matches full names, first or last names alone, hyphenated surnames and near-misspellings, and lists people whose titles contain a `directory.priority_titles` entry (usually the owner's team) first.
- **One clear match** (the only result, the only one on the owner's team, or the only one whose title or location fits the context): use that spelling and say in your reply which directory entry you picked.
- **Several plausible matches, none, or no directory:** ask the owner, and offer the top candidates (name, title, location) instead of asking for a last name. Don't pick one on rank alone.
- An existing page always wins over the directory. Aliases on people pages (for example a "Jon" alias on a page for someone whose name is spelled "Jhon") settle dictation questions before the directory is consulted.
- People outside the organization (customers' staff, vendors, classmates at other schools) aren't in the directory, and neither is anyone who joined after the export. No match isn't a reason to doubt them.
- The directory is for spelling, title and location only. Never create a page just because someone is in it.

## The owner edits by hand
The owner sometimes edits notes in Obsidian. Always re-read a file right before changing it, make targeted Edits rather than rewriting whole files, and never overwrite the owner's edits. If a hand edit conflicts with what you're about to write, keep the owner's version and ask.

## Git
- Commit after every change set. `/log` commits as `log YYYY-MM-DD: N people, M todos`.
- One remote, `origin`: a **private** backup repo (see `README.md`). Push only `main`, only from `/log` step 7 or when the owner asks. Never add another remote, change `origin`'s URL, push with `--no-verify`, make the repo public, or force-push (except in a purge the owner asked for). If there's no `origin`, skip the push and say so once.
- A failed backup push never fails a log; the next push catches up. If the pre-push guard refuses, tell the owner what it listed.
- "Revert the last log" means `git revert --no-edit HEAD`. Confirm with the owner first if the last commit isn't a log commit.

## README
When a skill is added or changed, update `README.md` to match.
