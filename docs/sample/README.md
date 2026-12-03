# Sample: what the finished run should look like

`sample-video.mp4` is the agreed look for one QA run, made on a Mac with made-up data (a sales dashboard, ticket ITEM-101). Use it as the target when building the same thing on the office laptop.

The stages run left to right across the top: Ticket in, Read with SOP, Agree tests, Run tests, Write report, Show result. A clock in the corner shows the total time.

Frames, in order:
1. `1-ticket-card.png`: the ticket arrives with its 5 things to check.
2. `2-approval.png`: Claude proposes the checks and waits for a yes before anything runs.
3. `3-checks-running-excel-filling.png`: checks run on screen while the Excel report fills in row by row.
4. `3b-database-check.png`: a check against the database (read only).
5. `4-row-spotlight.png`: one result row is highlighted as it finishes.
6. `5-closing-line.png`: the final report: 4 of 5 passed, time with Claude, and "by hand" still to be measured.
7. `6-rerun.png`: a second run after a fix.

Along the bottom it always shows: test login only, database read only, nothing saved.
