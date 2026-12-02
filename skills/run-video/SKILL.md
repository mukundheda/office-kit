---
name: run-video
description: Turn a screen recording of a QA run and that run's run log into a finished video in the agreed design (stage pills along the top, a spotlight that follows each check, the Excel sheet filling row by row, a closing line, and a rerun beat when there is a rerun log). Use when the user says make the video, render the run, turn this recording into a clip, or has just finished a qa-run they recorded.
---

# Run video

Makes one video from one QA run. Everything that changes from video to video sits in a settings file, so
you change words, colours and pacing there, never in the code.

## What you need

- **The recording** of the run (mp4, mkv or mov). Start recording, then start the run.
- **The run log** the `qa-run` skill wrote (`run-log.jsonl` in the run folder).
- **A settings file.** Copy `settings.example.json` from this folder next to the recording, rename it
  (for example `item-101-video.json`) and fill in `recording` and `run_log`. Paths are relative to the
  settings file. Every other setting is explained in its `_notes` and has a sensible default.
- **Optional, a rerun log.** If the same ticket was run again after a fix, put that run's log in
  `rerun.log`. The video then ends with the sheet refilling with the rerun's real results. Without it
  there is no rerun beat.
- Python 3.10 or newer, ffmpeg (on Windows: `winget install Gyan.FFmpeg`), and Playwright with Chromium
  (`pip install playwright`, then `python -m playwright install chromium`).

## The one command

```
python "$HOME/.claude/skills/run-video/scripts/make_video.py" "C:/QA runs/ITEM-101/item-101-video.json"
```

The same line works in Git Bash and PowerShell. Use forward slashes and keep the quotes.

It prints the plan first (stages, when each row fills, how long the video runs), then draws every frame
and writes the video to `output`. A one-minute run takes about two minutes to draw.

Two useful variations:

- `--check` reads the settings and the run log, prints the plan and stops. It does not need ffmpeg or
  the recording. Run this first. If something in the run log does not fit (a check before the start,
  a line that goes back in time), it says which line and stops. If the run stopped early (later stages
  or the end line missing), the video shows the stages that did run and the plan says what is missing.
- `--stills` draws one picture per beat (ticket card, approval, checks running, a row filling, summary,
  closing line, rerun) next to the output. Look at these before drawing the whole video.

No recording yet? `python "$HOME/.claude/skills/run-video/scripts/make_sample.py" "out/sample"` makes a
made-up run (a drawn terminal and dashboard, a first run with one failed check and a rerun that passes)
with its own settings, so you can see the video first.

## Tweak per video

All in the settings file:

- **Words:** `title`, `ticket` (the card that opens the clip), `stages` (pill labels), `captions` (the line
  at the bottom of the clip, per check id or stage), `approval_text`, `safety`, `database_chip`,
  `closing` (put the by-hand time in `closing.by_hand`; left empty it says "to be measured"),
  `excel.file_name` (the sheet's name), `excel.findings`, `checks` (the expected value per check),
  `rerun.text` and `rerun.subtext`.
- **Where the spotlight goes:** `regions` names parts of the screen in recording pixels (for example
  `run` for the terminal, `dashboard` for the report). Screen checks go to `dashboard`, database checks to
  `run`, unless a check has its own `spot` in `checks`. To find pixel positions, open a frame of the
  recording in Paint and read the position under the mouse.
- **Lining up:** `recording_offset` is how many seconds into the recording the run started. If the first
  row fills before or after the check visibly finishes on screen, change it.
- **Pacing:** `pacing` holds how fast the run plays and how long each beat holds so a room can read it
  (ticket card, approval, each finished check, closing line). Longer holds make a longer video.
- **Look:** `colors` (charcoal background, green for screen checks, blue for database checks) and `logo`.
- **The real sheet:** `excel.region` shows a real Excel window from the recording instead of the drawn
  sheet; `excel.screenshot` shows a picture of the real workbook when the sheet opens up at the end.

## Before you share it

Watch the whole video once, start to end. Check that:

- Nothing private is on screen: other windows, emails, names, the taskbar. Use `recording_crop` to show
  only the part of the screen that matters, then draw it again.
- Each row fills when its check finishes on screen (if not, fix `recording_offset`).
- The spotlight sits on the right thing for every check (if not, fix `regions` or that check's `spot`).
- The closing numbers are true: the by-hand time is one you measured, or it says "to be measured".
- The summary row and the rerun beat match the real results (a failed or blocked check is never shown
  as PASS; the rerun shows only if you gave a rerun log).
- The ticket number and title are ones you are allowed to show outside the team.
