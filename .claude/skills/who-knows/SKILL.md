---
name: who-knows
description: Find the coworkers who know most about a topic, ranked by mentions and recency, with sources and a suggested first message. Use when the owner runs /who-knows or asks who to talk to about something.
argument-hint: "<topic>"
---

# /who-knows

Topic: $ARGUMENTS

Read-only: don't change any files unless the owner asks. The one exception is adding a missing term to `glossary.md` (step 1).

1. **Pick search terms:** the words themselves, abbreviations and synonyms (e.g. "SSO" / "single sign-on" / "Okta" / "login"), singular and plural. `grep -n "^### " glossary.md` lists each term's heading and expansion, which helps you find acronyms and expansions. If the topic is a domain term missing from the glossary, add it after answering (no approval needed, per `CLAUDE.md`), mention it, and commit as `terms YYYY-MM-DD: add <terms>`.
2. **Run** `python3 .claude/tools/brain.py who "term one" term2 …` (quote multi-word terms). It adds the `aliases` of any topic, project or dev-tool page whose slug, title or alias matches a term, then scores each person:
   - score = distinct days the person is linked in the same daily-note bullet or paragraph as a term or a matching page link (a parent bullet or `###` heading counts), plus stakeholder lines on matching projects. The generated `people-who-know.md` uses the same daily-note links, so there's no hand-kept table to add
   - ranked by score, then the last date; each line shows the person's role and up to 3 sources
3. **Read only the top sources** you need to explain why each person knows the topic (usually the matched topic or project page and one or two daily notes). Role and ownership break near-ties (an owner or lead beats a bystander). If the script matched nothing, it lists the nearest pages; a targeted `grep -rniE` over `topics projects daily` is the fallback.
4. **Output:**

```
## Who knows about <topic>

1. [[people/...]] — N mentions, last YYYY-MM-DD — why them in one line — sources: [[daily/...]], [[topics/...]]
2. …

Suggested first message (to #1):
> …
```

- Show at most 5 people. If nobody matches, say so, name the nearest related topics you found, and suggest who might know how to find out (the team lead or a project's stakeholders).
- Write the message in their style (from their people page): short, with the ask up front and one line of context. No personal data; describe cases abstractly.
- If there's no `topics/` page for this topic yet, offer to create one from what you found.
