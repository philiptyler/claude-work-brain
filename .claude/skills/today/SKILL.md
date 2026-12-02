---
name: today
description: Prioritized plan for today from todo.md, the last ~5 daily notes, and open threads on people pages. Use when the owner runs /today or asks what to work on today.
---

# /today

Read-only: don't change any files unless the owner asks.

1. Run `python3 .claude/tools/brain.py today`. It prints the date and weekday, the open todos already ranked (overdue > due today > P1 > due this week > P2 > P3, then due date, then age) with signal tags (`overdue`, `due-today`, `this-week`, `stale`, age in days), open threads grouped as I owe / Waiting on / Other, and any unparsed `todo.md` lines. Every line carries its `file:line`.
1b. Run `python3 .claude/tools/brain.py prs --open` (same call, in parallel). It's a read-only GitHub snapshot through `gh` (one GraphQL call) of every **open** PR I'm involved in: mine (open or draft), ones I'm asked to review by name or assigned to, and ones I've commented on or reviewed. Each line has its state, review decision, unresolved review threads (and how many are mine), failing checks, last update, a suggested action, and `in the vault:` lines. It's a snapshot, not a sync: it writes no marker, and `/log` still owns the `**PR sync**` marker. If it prints ⚠️ (gh missing, logged out, rate limit), say so in the PR Overview and carry on. If it prints "PR sync is off", leave the PR Overview section out entirely.
2. Don't read whole files. Read only what the script can't judge: unparsed lines, stale or overdue items, and the recent daily notes (`python3 .claude/tools/brain.py context <name>` or a targeted Read) when you need to check whether something is blocking someone, was asked about more than once, or came from a manager or lead.
3. Pick and explain. The script's order is a starting point. Adjust it for: blocking someone else; asked about more than once; asked by a manager or lead. You write every reason.
4. Output:

```
## Today — YYYY-MM-DD (Weekday)

### P1 (max 3)
1. Task — reason ("blocking X", "manager asked twice", "due Friday") [[source]]

### Also today
- Task — reason [[source]]

### Stale
- Task — open since YYYY-MM-DD with no mention in the last 5 days / overdue since YYYY-MM-DD

### I owe people
- [[people/...]] — what I owe (since YYYY-MM-DD)

### PR Overview
**Mine**
- [repo#N](url) Title — draft/open, review state, threads/checks — what's next (e.g. "waiting on Sarah since 2026-11-16", "approved: land it")
**Reviewing / assigned**
- [repo#N](url) Title — by [[people/...]] — what's next ("review requested", "new commits since my review")
**Commented on, still open**
- [repo#N](url) Title — by [[people/...]] — what's next ("my threads unresolved", or "nothing for me")
```

Rules:
- At most 3 P1s, even if `todo.md` has more. Say which P1s you bumped and why.
- Every item gets a one-line reason and a link to its source.
- An item is stale if it's older than 7 days and not mentioned in the last 5 daily notes, or past its due date.
- If any todo priorities look wrong, suggest changes at the end (one line each). Don't edit.
- **PR Overview:** list every PR the snapshot prints, one line each, quick to scan. Write `none` for an empty group. Write what's next in your own words from the suggested action, and use people links for names. PR titles and states only: no PR bodies, review text or comment text. A PR needing my action (review requested, approved and ready to land, changes requested, unresolved threads on mine) that's urgent enough also belongs in P1 or Also today: blocking the author, or tied to a due todo. Otherwise the overview is enough. If a PR has no todo (`in the vault: nowhere yet`) but needs my action, say so; `/log` adds the todo.
- Abstract wording only, no personal data.
- If the script prints `archive due`, add one line at the end saying that many Done todos will move to `archive/todo/` on the next `/log` (or now, if the owner asks).
