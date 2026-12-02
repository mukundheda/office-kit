# Office kit

A small set of Claude Code skills for QA work on a Windows laptop: run a QA ticket with Claude and watch
the Excel report fill in live, turn a recorded run into a short video, keep an honest log of time saved,
and run a few Claude sessions side by side without losing track.

| Skill | What it is for |
|---|---|
| `qa-run` | Paste a ticket, agree the tests, Claude runs them (Power BI in the browser, database read only) and fills your Excel report row by row. |
| `run-video` | Turn a screen recording of a run, plus the run's timing log, into a video with stage pills, spotlight and the Excel filling beside it. |
| `time-log` | One line per task: minutes with Claude (measured) against minutes by hand (estimate, marked). |
| `main-and-lanes` | One "main" chat hands pieces of work to other chats ("lanes") and keeps them in step. |
| `session-save` | Save what a session learnt and leave a note the next session starts from. |

Your SOP, report template, logo and work files never go in this folder. The skills read them from the
paths you set in your own settings file.

## Install (about 10 minutes)

1. **Python 3.10 or newer** from python.org. In the installer, tick "Add python.exe to PATH".
2. **ffmpeg** (for videos). In a terminal: `winget install Gyan.FFmpeg`. Close and reopen the terminal,
   then `ffmpeg -version` should print a version. Restart Cursor too: Claude Code inside it keeps the old
   PATH until Cursor itself restarts.
3. **A screen recorder.** The Snipping Tool in Windows 11 records the screen already. If you want more
   control, `winget install OBSProject.OBSStudio`.
4. **Python packages**, in the kit folder:
   ```
   python -m pip install -r requirements.txt
   python -m playwright install chromium
   ```
5. **Claude in Chrome** extension in Chrome, signed in, so Claude can drive Power BI in the browser.
6. **Copy the skills.** Copy each folder inside `skills\` into `%USERPROFILE%\.claude\skills\`
   (in File Explorer, paste `%USERPROFILE%\.claude` into the address bar; make a `skills` folder if there
   is none). Restart Cursor.
7. **Settings.** Make the folder `%USERPROFILE%\.office-kit\`, copy `settings.example.json` into it as
   `settings.json`, and fill in your paths. No passwords go in it: the database line uses your Windows
   login (`-E`). The real safety for the database is the login itself: it should only have read rights.

## First run (5 minutes)

1. In Claude Code, say: **"QA this item"** and paste a small ticket.
2. Answer its questions, read the test plan, and say yes when it looks right. Nothing runs before that.
3. Watch Excel open and fill one row per check.
4. At the end, say **"add this run to the time log"** and give your by-hand estimate when asked.
5. Optional: record the screen during the run, then say **"make a video of this run"**.

## Before sharing anything made with this kit

Run the leak scan on any folder you are about to share:

```
python tools\leak_scan.py <folder> --words <your private word list>
```

Keep your private word list (company names, people, project names) outside this folder.

## Tests

`python -m pytest tests` runs the checks for the scripts. They do not need Excel, Power BI or a database.
