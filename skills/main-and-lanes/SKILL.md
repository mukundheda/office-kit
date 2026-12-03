---
name: main-and-lanes
description: Run one "main" Claude session that hands pieces of work to several "lanes" (other Claude sessions, for example the deck in one and the video in another) and keeps them in step. Use when the user says be main, run lanes, start a lane, split this into lanes, or when a session is told it is a lane and must report to main.
---

# Main and lanes

One person, one laptop, a few Claude sessions at once. **Main** plans, starts lanes, answers their
questions and is the only session that brings decisions to you. **Lanes** each do one piece of work and
report back once. Everything they share lives in one folder, so nothing depends on memory.

## The shared folder

Main keeps a folder named in the settings file as `lanes_folder` (default: a `lanes` folder next to the
work). Inside it:

- `tasks.md`: the task list. One line per piece of work: lane name, what done looks like, state
  (waiting, running, blocked, ready, done). Main is the only one who edits it.
- `<lane>/start.md`: the start prompt main wrote for that lane.
- `<lane>/report.md`: the lane's report, written once at the end (or when blocked).
- `<lane>/status.txt`: one word the lane keeps current: `running`, `waiting` (stopped for HOLD) or `saved`.
- `<lane>/questions.md`: questions the lane needs answered, each with the lane's own pick.
- `HOLD`: an empty file. While it exists, lanes finish the step they are on, then wait.

## As main

1. **Plan first.** Split the job into pieces that do not edit the same files. Two lanes writing one file
   will overwrite each other; if two pieces must touch one file, they go in one lane or one after the other.
2. **Write each lane's start prompt** into `<lane>/start.md` using the template below, then add its line
   to `tasks.md`.
3. **Start the lane:** open a new Claude Code chat (a new tab in Cursor), and paste one line:
   `Read and follow this: <full path to start.md>`. Name every session so it can be found again: main
   opens each lane already named (for example "lane deck"), or the first line typed in a new tab is
   `/rename <name>`. How to open a named tab: `docs/naming-sessions.md`. Main names itself the same way
   ("main" plus the job). The lane writes `running` into its `status.txt`. If your Claude Code has background sessions or the
   SendMessage tool, you may use them instead, but the folder stays the record.
4. **Check in** by reading `report.md` and `questions.md` files, not by asking lanes how it is going.
5. **One decision at a time to the user.** Collect lane questions, answer the ones you can from what has
   already been decided, and bring the user only what needs them: one question, your pick first, the
   options in plain words. Write the answer into the lane's `questions.md` under the question.
6. **Changing something lanes depend on** (a shared file, a design, a decision): create `HOLD`, wait until
   every running lane's `status.txt` says `waiting` (or 2 minutes passed with no change), make the change, write what changed into `tasks.md`, delete `HOLD`.
7. **When a lane says ready,** read what it made before telling the user it is done. A lane's own "it
   works" is a claim; check the thing it points to.

## As a lane

1. Read your `start.md` fully before doing anything.
2. Do only your piece. If you need a file another lane owns, ask main in `questions.md`.
3. Before every step, check for `HOLD`. If it is there, finish the current step, write `waiting` into
   your `status.txt`, and check again every minute. When HOLD is gone, read `tasks.md` for what changed,
   write `running`, and go on.
4. Questions that need thinking (wording, design, options) go to main in `questions.md`, with your pick
   first. Never ask the user directly; main decides what reaches them.
5. Report **once**, when done or blocked, in `report.md`:
   - first line: `READY`, `BLOCKED` or `WAITING`, then one sentence;
   - what you made (file paths) and how you checked it (what you ran, what it showed);
   - what you did not check, and what you would look at next.
6. Then update nothing else and stop.

## Start prompt template

```
You are lane <name>. Main is the chat that sent you here.
Shared folder: <lanes_folder>. Your files: <lanes_folder>/<name>/.

The job: <one paragraph, what and why>
Done means: <what exists when you finish, and how anyone can check it>
Files you own: <list>. Files you must not edit: <list>.
Read first: <files>.

Rules: check for HOLD before each step. Questions go to questions.md with your pick.
Report once in report.md (READY / BLOCKED / WAITING first). Say what you checked and how,
and what you did not check.
```

## Keep it small

Two or three lanes is plenty for one person. A lane for anything under about 15 minutes costs more
than it saves; do that in main.
