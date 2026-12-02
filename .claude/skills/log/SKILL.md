---
name: log
description: File a raw brain-dump into the work brain. Writes the daily note (the only place history goes), updates people/project/topic pages when their state changes, adds todos, optionally syncs the owner's GitHub PRs (reviews, approvals, merges, review requests) into todos and pages, keeps personal data out (abstract wording only), commits to git and pushes the backup. Use when the owner runs /log, says "log this", or pastes or dictates what happened.
argument-hint: "[brain-dump text, or paste it after]"
---

# /log

Raw dump:

$ARGUMENTS

If the dump above is empty, ask the owner to paste or dictate it, then continue.

Follow `CLAUDE.md` for every convention (the no-personal-data rule, page templates, links and history, todo format and archive, dates, names, hand edits). Re-read each file right before you change it.

## Steps

0. **Prepare.** Run `date +%F` for today's date. Match names and topics to existing pages with `python3 .claude/tools/brain.py resolve "Name one" name2 …` (all names in one call; add `--type person` to limit it). `exact` is a match. For any person that comes back `ambiguous`, `fuzzy` or `none`, look them up in the people directory next, if one is set up: `python3 .claude/tools/brain.py directory "Name one" name2 …` (see "Names" in `CLAUDE.md` for how to read the result; "No directory found" just means there isn't one). Ask the owner only about the names that are still unsettled (step 1). When the vault is new and has few people pages, most names come back `none`; that's expected. Before editing a page, `python3 .claude/tools/brain.py context <name>` shows its open threads and open questions with line numbers, so you can find where to edit, plus its last daily-note mentions (`brain.py history <name>` for more). **Still re-read each file right before you change it.**

0b. **PR sync (optional).** Run `python3 .claude/tools/brain.py prs`. If it prints "PR sync is off", skip this step entirely: no marker, nothing in the report. Otherwise it reads the owner's GitHub PRs through `gh` (read-only, as whoever `gh` is logged in as): PRs they authored, PRs where they're a requested reviewer **by name** or an assignee (team/CODEOWNERS requests are skipped), and PRs they've reviewed. It shows what changed since the last `**PR sync**` marker in the daily notes (7 days back if there's none): reviews, approvals, change requests, comments from people (bots dropped), pushes to PRs they review, merges and closes. Each PR has a suggested action and `in the vault:` lines (todo and page lines that mention it, by URL, `repo#N`, `PR #N` or its ticket ID). Treat the result as part of the dump:
   - **My PRs:** approved → the todo becomes "land it" (P1 if a reviewer's waiting on nothing else); changes requested or new comments → a todo to address them; merged → close its todo (`— done <today>`), close matching threads on reviewers' pages, and update project pages (Decisions, status, the ticket's line in Links); closed without merging → ask the owner why before closing anything.
   - **Others' PRs:** review requested by name, or new commits since my last review → a todo (P1 if the author is waiting on it, otherwise P2) plus an `I owe: review …` thread on the author's people page; my review submitted, or the PR merged or closed → close both.
   - **Dedupe:** when `in the vault:` points at an existing todo or thread, update that one instead of adding a new one. "nowhere yet" means it's new. Match PR authors and reviewers to people pages the usual way; logins map to people through the directory's email (`jdoe` → `jdoe@company.com`, plus `github.login_suffix` from `brain.config.json` if set).
   - **Daily note:** under `## Notes`, one bullet `- **PR sync** (through <time from the output's "Write the next marker as" line>): …` with a linked sub-bullet per PR that changed. Write `nothing new` if none did. Always write the marker, because it's where the next sync starts from. Use the time the command printed, not a time you make up.
   - **If it prints ⚠️ errors** (gh missing, logged out, rate limit), say so in the report, don't write a marker, and carry on with the rest of the log. If `gh` isn't installed at all, mention once that PR sync can be turned off in `brain.config.json`.
   - PR titles and states only. Don't copy PR bodies, review text or comment text into notes; open the PR (`gh pr view <n> -R <repo> --comments`) only if the owner asks what a comment said, and put abstract wording in the notes.

1. **Personal data and names pass.** Before writing anything:
   - Find everything that identifies a private person who isn't a coworker: customers', clients', students', applicants' or (in healthcare) patients' and members' names; account, customer, order, policy, student or medical record numbers; birth dates; government IDs; card numbers; phone numbers; personal emails; home addresses; and case details specific enough to point at one person. Also any secret (API key, token, password, private key). **None of it gets written.** Plan an abstract wording for each ("a customer whose refund failed twice"). If a case has to be found again, point to where it already lives (the ticket, the CRM record, the meeting) without copying identifiers. If the abstract version would lose something the owner needs, ask them in the step's one message.
   - Turn relative or non-ISO work dates ("Friday", "9/24") into YYYY-MM-DD.
   - Resolve every person mentioned: people pages first, then the directory (step 0). A single clear directory match (for example the only match on the owner's team, or one whose title fits what the dump says they do) gives you the full, correctly spelled name, plus their title and location for a new page's `Directory` line. Use it, and list it in the report as "matched via directory" so the owner can catch a wrong pick. If a name is still ambiguous after that (several plausible directory matches, or none at all, or no directory), **stop and ask the owner**, with all name questions in one message. Offer the top directory candidates (name, title, location) as choices rather than asking for a last name. Also ask when a due date or owner is unclear enough to matter. Wait for the answers, then continue.
   - Leaving personal data out doesn't need approval. It's listed in the report (step 5). Don't wrap anything in a PHI span: spans are only for quarantining personal data found in an existing note (see `CLAUDE.md`), and a span blocks the backup push.

2. **Daily note.** Write or merge into `daily/<today>.md` with the sections Summary, Meetings, Decisions, Action Items, Notes. Clean up the dump: fix dictation errors, group related points, keep the owner's meaning, and drop nothing of substance. This is the only place the day's history is written, so link every person, project and topic in each bullet or paragraph about them (or in its parent bullet or `###` heading). No personal data, and no PHI spans or flag. When the note already exists, merge into its sections and keep any hand edits.

3. **Pages (current state only).** Create a page from the template the first time a person, project or topic comes up. Edit an existing page only when its state changes; never append dated log lines, and don't touch "People who know" (it's generated). Use abstract wording, never personal data.
   - People: update role, team, how we met and communication style when the dump reveals them, and add or close items under Open threads (things the owner owes them, or they owe the owner).
   - Projects: add dated Decisions, update Stakeholders, add or resolve Open questions, change `status`.
   - Topics: rewrite or extend the Summary when something new is learned.
   - Dev tools (`dev-tools/<slug>.md`, template in `CLAUDE.md`): when the owner starts using a tool, or pastes setup or usage notes for one, create or update its page. Keep their structure and commands, rewrite them to the house style, and put the day's use in the daily note. Update the page when setup, access, commands, gotchas or follow-ups change. Names of secrets only, never their values.

3b. **Glossary.** For every domain term, acronym or named program in the dump that isn't in `glossary.md` yet, add an entry in alphabetical order, following the `glossary.md` rules in `CLAUDE.md`. Don't ask first. For a term that's already there, add `[[daily/<today>]]` to its `Seen` line and extend `In our work` if the dump taught something new. Abstract wording only; link to the daily note instead of copying case details. Grep for the term (and its expansion) before adding so you don't duplicate it.

4. **todo.md.** Add every action item under `## Open` in the todo format, with source `[[daily/<today>]]`. Pick a priority: P1 for blocking someone, due within 2 days, or asked by a manager; P2 for this week; P3 otherwise. Don't add duplicates; update the existing item instead. If the dump says something is done, check it off and move it to `## Done` with `— done <today>`. If `python3 .claude/tools/brain.py today` shows `archive due`, move those Done items to `archive/todo/<YYYY-MM>.md` (see `CLAUDE.md`).

5. **Report.** Print a short report:
   - files created or updated (as paths)
   - PR sync: one line per PR that changed (what changed, and what you did about it in todos, threads and pages), "nothing new", or the gh error (leave this line out if PR sync is off)
   - personal data left out: one line per kind, never the value (for example "a customer name and an account number, reworded as 'a customer on the legacy plan'"), or "none"
   - todos added or closed
   - terms added to or updated in `glossary.md`
   - names matched via the directory (dump name → full name, title)
   - open questions for the owner (unclear facts, guessed roles, possible duplicates)

6. **Commit.** Run `python3 .claude/hooks/phi_index.py`, then `git add -A && git commit -m "log <today>: N people, M todos"`. N is the number of people linked in today's daily note by this log and M the number of todos added. The pre-commit hook also regenerates `people-who-know.md`. If the pre-commit check fails, fix the listed notes (reword real personal data out, rewrite work dates as ISO, ask the owner about other false positives) and commit again. Never tag a false positive as personal data to get the commit through.

7. **Back up.** Only after the commit succeeds, run once: `git push origin main --quiet || echo "⚠️ Backup push failed — will retry next /log"`. If no `origin` remote is set up, skip this and mention it in the report once. Never retry, force or `--no-verify` it, and never count a failed push as a failed log: the next `/log` pushes any commits this one missed. If the pre-push guard refused the push, tell the owner which notes and lines it listed. Don't edit notes to get the push through; ask them whether each one is personal data (purge it) or a false positive (fix the detector in `phi_guard.py`, with a test).
