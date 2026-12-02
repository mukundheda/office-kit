"""Time log: with-Claude minutes are measured, by-hand minutes are marked as estimate or measured."""
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "time-log" / "scripts"))
import time_log  # noqa: E402

T0 = datetime.datetime(2026, 1, 5, 9, 0, 0)


def test_start_stop_measures_minutes_with_claude(tmp_path):
    log = tmp_path / "time.csv"
    time_log.start(log, "Build report", "Sales", now=T0)
    mins = time_log.stop(log, "Build report", now=T0 + datetime.timedelta(minutes=12, seconds=30))
    assert mins == 12.5
    assert time_log.read(log)[0]["minutes_with_claude"] == "12.5"


def test_cannot_stop_what_never_started_or_start_twice(tmp_path):
    log = tmp_path / "time.csv"
    with pytest.raises(SystemExit):
        time_log.stop(log, "Nothing")
    time_log.start(log, "A", now=T0)
    with pytest.raises(SystemExit):
        time_log.start(log, "A", now=T0)


def test_closing_line_says_to_be_measured_until_a_by_hand_number_exists(tmp_path):
    log = tmp_path / "time.csv"
    time_log.start(log, "A", now=T0)
    time_log.stop(log, "A", now=T0 + datetime.timedelta(minutes=10))
    assert time_log.report(time_log.read(log))["by_hand_label"] == "to be measured"
    time_log.by_hand(log, "A", 90)
    r = time_log.report(time_log.read(log))
    assert r["by_hand_label"] == "90 min (estimate)" and r["by_hand_estimated"] == 1
    time_log.by_hand(log, "A", 80, measured=True)
    assert time_log.report(time_log.read(log))["by_hand_label"] == "80 min (measured)"


def test_mixed_estimates_and_measured_say_partly_estimated(tmp_path):
    log = tmp_path / "time.csv"
    for name, sec in (("A", 600), ("B", 300)):
        time_log.start(log, name, now=T0)
        time_log.stop(log, name, now=T0 + datetime.timedelta(seconds=sec))
    time_log.by_hand(log, "A", 60, measured=True)
    time_log.by_hand(log, "B", 30)
    r = time_log.report(time_log.read(log))
    assert r["by_hand_label"] == "90 min (partly estimated)" and r["minutes_with_claude"] == 15.0


def test_a_qa_run_log_becomes_one_line_with_its_measured_time_and_failures(tmp_path):
    run = tmp_path / "run.jsonl"
    lines = [
        {"event": "start", "t": 0, "at": "2026-01-05T09:00:00", "ticket": "ITEM-101", "title": "Totals"},
        {"event": "check", "t": 50, "at": "x", "id": "1", "result": "fail"},
        {"event": "check", "t": 70, "at": "x", "id": "2", "result": "pass"},
        {"event": "end", "t": 270, "at": "x"},
    ]
    run.write_text("\n".join(json.dumps(x) for x in lines))
    log = tmp_path / "time.csv"
    task = time_log.from_run(log, run, "Sales")
    row = time_log.read(log)[0]
    assert (task, row["minutes_with_claude"], row["issues_caught"]) == ("QA ITEM-101: Totals", "4.5", "1")
    with pytest.raises(SystemExit):
        time_log.from_run(log, run)   # the same run is never counted twice


def test_an_unfinished_run_is_refused(tmp_path):
    run = tmp_path / "run.jsonl"
    run.write_text(json.dumps({"event": "start", "t": 0, "at": "2026-01-05T09:00:00"}))
    with pytest.raises(SystemExit):
        time_log.from_run(tmp_path / "time.csv", run)


def test_a_rerun_of_the_same_ticket_is_its_own_line(tmp_path):
    log = tmp_path / "time.csv"
    for start in ("2026-01-05T09:00:00", "2026-01-05T11:00:00"):
        run = tmp_path / ("run-%s.jsonl" % start[11:13])
        run.write_text("\n".join(json.dumps(x) for x in [
            {"event": "start", "t": 0, "at": start, "ticket": "ITEM-101", "title": "Totals"},
            {"event": "end", "t": 60, "at": "x"}]))
        time_log.from_run(log, run)
    assert len(time_log.read(log)) == 2


def test_log_open_elsewhere_says_so_and_keeps_the_old_file(tmp_path, monkeypatch):
    log = tmp_path / "time.csv"
    time_log.start(log, "A", now=T0)
    before = log.read_bytes()

    def locked(self, target):
        raise PermissionError("in use")

    monkeypatch.setattr(pathlib.Path, "replace", locked)
    with pytest.raises(SystemExit) as e:
        time_log.start(log, "B", now=T0)
    assert "open in another program" in str(e.value)
    assert log.read_bytes() == before and not (tmp_path / "time.csv.tmp").exists()


def test_a_log_resaved_with_semicolons_is_refused_plainly(tmp_path):
    log = tmp_path / "time.csv"
    log.write_text("date;project;task;started\n2026-01-05;x;A;2026-01-05T09:00:00\n")
    with pytest.raises(SystemExit):
        time_log.read(log)
