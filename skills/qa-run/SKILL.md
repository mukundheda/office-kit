---
name: qa-run
description: QA a ticket end to end. The user pastes a ticket (for example from Codebeamer), the skill reads their QA SOP, agrees a test plan with them, runs the checks in Power BI in the browser and in the database (read only), and fills their Excel test report live, row by row, while keeping a timing log. Use when the user says QA this, test this item, run QA on, or pastes a ticket and asks for testing.
---

# QA run

Six stages, always in this order. Each one is logged with its time, because the timing log feeds the
video and the time log later.

| # | Stage | What happens |
|---|---|---|
| 1 | Ticket in | The user pastes the ticket. |
| 2 | Read with SOP | You read the ticket against their QA SOP. |
| 3 | Agree tests | You propose the test plan, ask about anything unclear, and they approve it. |
| 4 | Run checks | Screen checks in Power BI, database checks, each result written into Excel as it finishes. |
| 5 | Write report | The summary and formatting their report needs, then save. |
| 6 | Show result | Bring the finished workbook to the front and give the user the result in plain words. |

## Before the first run

Read the settings file, `"$HOME/.office-kit/settings.json"` (see `settings.example.json` in the kit). If it is missing, or a path in it does not exist, stop and ask the user to fill that one value.
The SOP, the Excel template, any logo and every work file stay where the settings point; never copy them
into the kit folder.

Make a run folder inside `runs_folder`, named `<ticket>_<YYYY-MM-DD>_<HHMM>` (for example
`ITEM-101_2026-01-05_0930`). In the ticket part keep only letters, digits and `-`: Windows refuses `:` `/`
`\` `*` `?` `"` `<` `>` `|` in names. The run log, the Excel copy and any screenshots for this run go there. A rerun gets a new folder; past runs are never overwritten.

Tell the user: **start the screen recorder now** if this run should become a video, then go on.

## Commands

Write every command exactly like this, in quotes with forward slashes, so it works in Git Bash and
PowerShell alike. `S` is the scripts folder, `CFG` the settings file, `RUN` this run's folder:

```
S="$HOME/.claude/skills/qa-run/scripts"      CFG="$HOME/.office-kit/settings.json"
python "$S/run_log.py" "$RUN/run-log.jsonl" summary
```

(In PowerShell set them as `$S = "$HOME/.claude/skills/qa-run/scripts"`, and so on.) Below, `L` stands for
`python "$S/run_log.py" "$RUN/run-log.jsonl"` and `X` for `python "$S/excel_live.py"`.

## Logging (every stage, every check)

- At the very start: `L start --ticket "<id>" --title "<ticket title>"`
- At each stage: `L stage-start "<stage name>"` and `L stage-end "<stage name>"`, names exactly as in
  the table above.
- When the user approves the plan: `L approved`
- After each check: `L check --id <n> --title "<what was checked>" --kind screen|database --result pass|fail|blocked`.
  It prints the line it wrote, including `seconds` (how long the check took). Check ids are unique; a
  check run again gets a new id such as `3b`.
- At the very end: `L end`, then `L summary` to show the stage times.

## Stage 2: read with the SOP

Read the SOP file in full each run (it may have changed). From the ticket, list what changed and which
test types the SOP asks for that kind of change. Note anything the ticket does not say but the SOP needs
(filters, date ranges, expected numbers, which report page).

## Stage 3: agree the tests

Ask about the unclear points one at a time, each with your best guess first, so the user can just say
yes. Then show the test plan as a numbered table: id, what is checked, screen or database, expected
result, how it is checked. **Nothing runs until the user approves the plan.** Log `approved` the moment
they do. If they change the plan, show it again and wait for a yes.

## Stage 4: run the checks

Open the run's Excel first so the user watches it fill:
`X open "$CFG" "$RUN/<ticket>.xlsx"`
If it says Excel is not reachable, tell the user the file will fill but not live, and carry on.

Then, for each check in plan order:
- **Screen checks:** use Claude in Chrome on the Power BI report in the browser. Set the filters the
  check needs, read the visual's numbers, take a screenshot into the run folder.
- **Database checks:** `python "$S/db_query.py" "$CFG" "SELECT ..."`. One plain SELECT, no comments, no
  semicolons; the script refuses anything else (put an odd column name in [brackets]). Show the query and
  the answer.
- Compare against the expected result. Log the check first (`L check ...`), then write its row at once,
  with the `seconds` the log printed:
  `X row "$CFG" "$RUN/<ticket>.xlsx" --id <n> --title "..." --kind screen --result pass --seconds <s> --note "<what was seen>"`
- If Excel says it is busy, ask the user to click out of the cell; never type into the workbook yourself.

A check you cannot complete is `blocked`, with the reason in the note, never a guessed pass.

Safety, always: the test login only, the database read only, nothing in Power BI is saved or published.

## Stage 5: write the report

Follow the formatting rules in the SOP (summary row, colours, sign-off fields). Fill only cells the
template expects. Save with `X close "$CFG" "$RUN/<ticket>.xlsx"`, which also brings the workbook to the front.

## Stage 6: show the result

The workbook is in front after `close`. Tell the user in two or three plain sentences: how many checks, how many
passed, what failed and why, and where the file is. Offer to add this run to the time log
(`time-log` skill, `from-run`).

## Rerun

After a fix, run the same plan again in a new run folder. If the plan is unchanged, ask the user once
"same plan as before?" and log `approved` on their yes; if anything changed, go through stage 3 again. The video can show the rerun beside the first run.
