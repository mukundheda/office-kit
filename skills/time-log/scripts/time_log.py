"""Time log: one line per task, minutes by hand against minutes with Claude.

"With Claude" is always measured (a start and stop, or a QA run log). "By hand" is your estimate and is
marked as one, until you time a task by hand yourself and log it as measured.

Usage:
    python time_log.py <log.csv> start "Task name" [--project "Sales dashboard"]
    python time_log.py <log.csv> stop  "Task name"
    python time_log.py <log.csv> from-run <run log .jsonl> [--project ...]   QA run: minutes from its own log
    python time_log.py <log.csv> by-hand "Task name" 90 [--measured]        your minutes for the same task by hand
    python time_log.py <log.csv> report                                        totals, for the closing line

The file is a plain CSV, so you can open it in Excel (close it there before logging more).
"""
import argparse
import csv
import datetime
import json
import pathlib
import sys

COLS = ["date", "project", "task", "started", "minutes_with_claude", "minutes_by_hand", "by_hand_is", "issues_caught"]


def read(path):
    path = pathlib.Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if rows and "task" not in rows[0]:
        raise SystemExit("the time log's columns changed (was it saved from Excel with another separator?); "
                         "expected: %s" % ",".join(COLS))
    return rows


def write(path, rows):
    path = pathlib.Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:   # -sig so Excel reads it as UTF-8
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in COLS})
    try:
        tmp.replace(path)   # a crash midway never leaves half a file
    except PermissionError:
        tmp.unlink()
        raise SystemExit("the time log is open in another program (Excel?). Close it there, then run this again. "
                         "Nothing was written.")


def _find(rows, task, open_only=False):
    hits = [r for r in rows if r["task"] == task and (not open_only or not r["minutes_with_claude"])]
    return hits[-1] if hits else None


def start(path, task, project="", now=None):
    now = now or datetime.datetime.now()
    rows = read(path)
    if _find(rows, task, open_only=True):
        raise SystemExit("'%s' is already running; stop it first" % task)
    rows.append({"date": now.date().isoformat(), "project": project, "task": task,
                 "started": now.isoformat(timespec="seconds")})
    write(path, rows)


def stop(path, task, now=None):
    now = now or datetime.datetime.now()
    rows = read(path)
    r = _find(rows, task, open_only=True)
    if not r:
        raise SystemExit("'%s' was never started" % task)
    mins = (now - datetime.datetime.fromisoformat(r["started"])).total_seconds() / 60
    r["minutes_with_claude"] = "%.1f" % mins
    write(path, rows)
    return mins


def from_run(path, run_log, project=""):
    lines = [json.loads(x) for x in pathlib.Path(run_log).read_text(encoding="utf-8").splitlines() if x.strip()]
    if not lines or lines[0].get("event") != "start":
        raise SystemExit("not a run log: no start line")
    ends = [x for x in lines if x.get("event") == "end"]
    if not ends:
        raise SystemExit("this run has not ended yet, so its time is not known")
    task = "QA %s: %s" % (lines[0].get("ticket", ""), lines[0].get("title", ""))
    rows = read(path)
    if any(r["task"] == task and r["started"] == lines[0]["at"] for r in rows):
        raise SystemExit("this run is already in the time log: %s (started %s)" % (task, lines[0]["at"]))
    fails = sum(1 for x in lines if x.get("event") == "check" and x.get("result") == "fail")
    rows.append({"date": lines[0]["at"][:10], "project": project, "task": task, "started": lines[0]["at"],
                 "minutes_with_claude": "%.1f" % (ends[0]["t"] / 60), "issues_caught": str(fails)})
    write(path, rows)
    return task


def by_hand(path, task, minutes, measured=False):
    rows = read(path)
    r = _find(rows, task)
    if not r:
        raise SystemExit("no task named '%s' in the log" % task)
    r["minutes_by_hand"] = "%g" % float(minutes)
    r["by_hand_is"] = "measured" if measured else "estimate"
    write(path, rows)


def report(rows):
    done = [r for r in rows if r.get("minutes_with_claude")]
    paired = [r for r in done if r.get("minutes_by_hand")]
    with_claude = sum(float(r["minutes_with_claude"]) for r in paired)
    hand = sum(float(r["minutes_by_hand"]) for r in paired)
    measured = sum(1 for r in paired if r["by_hand_is"] == "measured")
    return {
        "tasks": len(done),
        "tasks_with_by_hand": len(paired),
        "by_hand_measured": measured,
        "by_hand_estimated": len(paired) - measured,
        "minutes_with_claude": round(with_claude, 1),
        "minutes_by_hand": round(hand, 1) if paired else None,
        # "to be measured" until any by-hand number exists; after that the label says how sure it is
        "by_hand_label": ("%.0f min (measured)" % hand if measured == len(paired) and paired else
                          "%.0f min (estimate)" % hand if paired and measured == 0 else
                          "%.0f min (partly estimated)" % hand if paired else "to be measured"),
    }


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("log")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("task"); s.add_argument("--project", default="")
    sub.add_parser("stop").add_argument("task")
    f = sub.add_parser("from-run"); f.add_argument("run_log"); f.add_argument("--project", default="")
    b = sub.add_parser("by-hand"); b.add_argument("task"); b.add_argument("minutes", type=float)
    b.add_argument("--measured", action="store_true")
    sub.add_parser("report")
    a = p.parse_args(argv)
    if a.cmd == "start":
        start(a.log, a.task, a.project); print("started: %s" % a.task)
    elif a.cmd == "stop":
        print("stopped: %s, %.1f min with Claude" % (a.task, stop(a.log, a.task)))
    elif a.cmd == "from-run":
        print("logged: %s" % from_run(a.log, a.run_log, a.project))
    elif a.cmd == "by-hand":
        by_hand(a.log, a.task, a.minutes, a.measured); print("by hand set for: %s" % a.task)
    else:
        print(json.dumps(report(read(a.log)), indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
