---
name: time-log
description: Keep a simple time log, one line per task, of minutes with Claude (measured) against minutes by hand (estimated and marked, or measured), so time saved is a real number. Use when the user says log time, time this, how much time did this save, add this run to the time log, or asks for the numbers for a deck.
---

# Time log

One CSV file (set as `time_log` in the settings file), one line per task. It opens in Excel.

`T` below means `python "$HOME/.claude/skills/time-log/scripts/time_log.py" "<time_log path from the settings>"`
(quoted, forward slashes, so it works in Git Bash and PowerShell). If the CSV is open in Excel, close it
there first; the script says so if you forget.

- **Starting a task with Claude:** `T start "<task>" --project "<project>"`. When it is done: `T stop "<task>"`.
  The minutes are measured from the clock, never typed in.
- **A QA run:** `T from-run "<run folder>\run-log.jsonl"`. Takes the time from the run's own log and
  counts failed checks as issues caught. The same run is never added twice; a rerun is its own line.
- **By hand:** ask the user how long the same task takes them by hand, then
  `T by-hand "<task>" <minutes>`. That is marked `estimate`. If they ever time it by hand for real, add
  `--measured`.
- **Numbers:** `T report`. Gives minutes with Claude, minutes by hand, and a label for the video's closing
  line: "to be measured" until any by-hand number exists, then "estimate", "partly estimated" or
  "measured", so a slide never shows a guess as a fact.

Ask for the by-hand number when the task is fresh, once per kind of task, not every time.
