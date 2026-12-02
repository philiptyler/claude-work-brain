---
name: draft
description: Draft an email or chat message (Slack, Teams, etc.) to a coworker, in a tone matched to the relationship and their style, using their people page and shared history. Use when the owner runs /draft or asks to write a message to someone.
argument-hint: "<person> <purpose> [email|slack|chat]"
---

# /draft

Arguments: $ARGUMENTS

1. **Parse.** The first word (or first and last name) is the person. A final `email`, `slack` or `chat` is the channel; the default is a chat message. Everything else is the purpose.
2. **Resolve the person** against `people/` file names and `aliases` (`python3 .claude/tools/brain.py resolve <name> --type person`). If there's no single page, check the directory with `python3 .claude/tools/brain.py directory <name>` if one is set up (see "Names" in `CLAUDE.md`). A single clear match gives you their full name and title to write from, though there's no shared history to draw on. If it's still ambiguous, ask the owner and offer the top directory candidates. Don't guess.
3. **Read context first:** their people page (role, communication style, open threads), then their recent history (`python3 .claude/tools/brain.py history <name> --limit 10`) and the daily notes it points to, plus any project or topic page related to the purpose.
4. **Write the draft:**
   - Match the tone to the relationship (new contact → polite and brief, with a line of context about who the owner is; established → casual and direct) and to any style they prefer.
   - Reference relevant shared history naturally ("following up on what you mentioned at standup Tuesday"), and anything the owner owes them that's relevant.
   - Keep it concise. Chat: 1–4 short lines, no greeting block or sign-off. Email: a subject line, then a short body.
   - **Never include personal data or secrets**: messages leave this laptop, and the vault holds none either. If a note somehow has a `<span class="phi">` tag, never copy its text, and tell the owner the note needs fixing. Describe cases abstractly ("a customer whose refund failed twice"). If the purpose truly needs an identifier, write a placeholder like `[account ID]` and note that the owner should share it through an approved secure channel.
5. **Output only** the draft, then one line: `Context used: …` (which pages and notes). Don't write any files.
