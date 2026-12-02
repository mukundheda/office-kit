---
name: session-save
description: Save what this session learnt and where the work stands, then write a continuation so a fresh session can pick it up. Use when the user says save session, save progress, wrap up, hand over, or when the chat is getting long (past about two thirds of the context window).
---

# Session save

Two jobs: keep what is worth keeping, and leave a note the next session can start from.

## 1. Pick what is worth keeping

Go through the session. Keep only:
- decisions made (and who made them, and why, in one clause);
- facts found that are not obvious from the files (how a tool behaves, a quirk, a number);
- corrections the user gave ("don't do X", "always Y");
- where the work stands: done, half done, blocked and on what.

Skip: things you only read, debugging steps (keep the fix, not the hunt), anything already written in
the project's files. If nothing is worth keeping, say so and go to step 3.

## 2. Write it where it belongs

- **Rules for how to work** (corrections, preferences): the project's `CLAUDE.md`, one line each, under a
  heading that fits. Change an existing line rather than adding a second one that says the same.
- **Facts and decisions:** `notes/decisions.md` in the work folder (create it if missing): date, the
  decision, why. Newest at the bottom.
- Never write passwords, keys or other secrets anywhere. Write where they live instead
  ("database login: in the password manager, entry 'reporting read-only'").

## 3. Write the continuation

Print it in the chat in full first, so the user can copy it, then save the same text to
`continuations/<name>.md` in the work folder (one file per piece of work; overwrite the old one).

```
## Continuation: <name>

Read first: <the 2 or 3 files that matter most, full paths>

Done so far: <2 or 3 sentences>

Where it stands: <branch and uncommitted files if it is a git folder; open files; anything running>

Next action: <the exact next step: a command, a file to edit, or a question to ask>

Not covered: <what this session did not check, and anything an earlier session did that is not here>
```

End the reply with one line on its own, in a code block, that the user can paste into a new chat:

```
Read and follow this: <full path to continuations/<name>.md>
```

## 4. If you are a lane

Also write `saved` into your `status.txt` and the continuation's path into `questions.md` (see the
main-and-lanes skill). Main then knows the lane stopped and where to restart it; `report.md` stays for the
one final report.
