"""The run log: one JSON line per moment of a QA run, so the video and the time log use real times.

Usage (from the skill, one command per moment):
    python run_log.py <log file> start --ticket "ITEM-123" --title "Sales page totals match"
    python run_log.py <log file> stage-start "Ticket in"
    python run_log.py <log file> stage-end "Ticket in"
    python run_log.py <log file> approved
    python run_log.py <log file> check --id 1 --title "Region filter total" --kind screen --result pass
    python run_log.py <log file> end
    python run_log.py <log file> summary        (prints stage and check times)

Stage names are the six in the qa-run skill: Ticket in, Read with SOP, Agree tests, Run checks, Write report,
Show result. One stage at a time, each once. Check ids are unique within a run (a check run again gets a
new id, such as 3b). Every line carries "t", seconds since the run started, plus "at", the wall clock time.
A check's "seconds" is the time since the previous check or stage start, so the video knows how long
each check took. Kinds: "screen" (Power BI in the browser) or "database" (read-only query).
"""
import argparse
import datetime
import json
import pathlib
import sys

KINDS = ("screen", "database")
RESULTS = ("pass", "fail", "blocked")


def read(path):
    path = pathlib.Path(path)
    if not path.exists():
        return []
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                raise SystemExit("run log line %d is not JSON: %s" % (n, line[:80]))
    return rows


def _now():
    return datetime.datetime.now()


def append(path, event, now=None, **fields):
    """Add one moment. Refuses moments that do not fit the run so far, so a bad log never reaches the video."""
    now = now or _now()
    rows = read(path)
    if event == "start":
        if rows:
            raise SystemExit("this run log already has a start; use a new file for a new run")
        t = 0.0
    else:
        if not rows or rows[0]["event"] != "start":
            raise SystemExit("run log has no start line; run 'start' first")
        if rows[-1]["event"] == "end":
            raise SystemExit("this run has ended; use a new file for a rerun")
        started = datetime.datetime.fromisoformat(rows[0]["at"])
        t = round((now - started).total_seconds(), 2)
    open_stages = _open_stages(rows)
    if event == "stage-start":
        if open_stages:
            raise SystemExit("stage still running: %s; end it first" % open_stages[0])
        if any(r["event"] == "stage-start" and r["stage"] == fields["stage"] for r in rows):
            raise SystemExit("stage already ran in this run: %s" % fields["stage"])
    if event == "stage-end" and fields["stage"] not in open_stages:
        raise SystemExit("stage was never started: %s" % fields["stage"])
    if event == "check":
        if any(r["event"] == "check" and str(r["id"]) == str(fields["id"]) for r in rows):
            raise SystemExit("check id %s is already in this run; give a check run again a new id, e.g. %sb"
                             % (fields["id"], fields["id"]))
        if fields["kind"] not in KINDS:
            raise SystemExit("kind must be one of %s" % ", ".join(KINDS))
        if fields["result"] not in RESULTS:
            raise SystemExit("result must be one of %s" % ", ".join(RESULTS))
        prev = [r["t"] for r in rows if r["event"] in ("check", "stage-start", "approved", "start")]
        fields["seconds"] = round(t - (prev[-1] if prev else 0.0), 2)
    if event == "end" and open_stages:
        raise SystemExit("stages still running: %s" % ", ".join(open_stages))
    row = {"event": event, "t": t, "at": now.isoformat(timespec="milliseconds")}
    row.update(fields)
    with pathlib.Path(path).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def _open_stages(rows):
    running = []
    for r in rows:
        if r["event"] == "stage-start":
            running.append(r["stage"])
        elif r["event"] == "stage-end" and r["stage"] in running:
            running.remove(r["stage"])
    return running


def summary(rows):
    """Stage times and check counts, worked out from the log alone."""
    stages, starts = [], {}
    for r in rows:
        if r["event"] == "stage-start":
            starts[r["stage"]] = r["t"]
        elif r["event"] == "stage-end":
            stages.append((r["stage"], round(r["t"] - starts.pop(r["stage"]), 2)))
    checks = [r for r in rows if r["event"] == "check"]
    end = [r["t"] for r in rows if r["event"] == "end"]
    return {
        "ticket": rows[0].get("ticket") if rows else None,
        "stages": stages,
        "checks": len(checks),
        "passed": sum(1 for c in checks if c["result"] == "pass"),
        "failed": sum(1 for c in checks if c["result"] == "fail"),
        "total_seconds": end[0] if end else None,
    }


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("log")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--ticket", required=True)
    s.add_argument("--title", required=True)
    for name in ("stage-start", "stage-end"):
        sub.add_parser(name).add_argument("stage")
    sub.add_parser("approved")
    c = sub.add_parser("check")
    c.add_argument("--id", required=True)
    c.add_argument("--title", required=True)
    c.add_argument("--kind", required=True)
    c.add_argument("--result", required=True)
    c.add_argument("--note", default="")
    sub.add_parser("end")
    sub.add_parser("summary")
    a = p.parse_args(argv)
    if a.cmd == "summary":
        print(json.dumps(summary(read(a.log)), indent=2))
        return
    fields = {}
    if a.cmd == "start":
        fields = {"ticket": a.ticket, "title": a.title}
    elif a.cmd in ("stage-start", "stage-end"):
        fields = {"stage": a.stage}
    elif a.cmd == "check":
        fields = {"id": a.id, "title": a.title, "kind": a.kind, "result": a.result}
        if a.note:
            fields["note"] = a.note
    print(json.dumps(append(a.log, a.cmd, **fields)))


if __name__ == "__main__":
    main(sys.argv[1:])
