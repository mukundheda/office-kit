"""run-video: the timeline a video is drawn from, built from a run log and a settings file.

These tests look only at what the video would show (which stage pill says what, when a sheet row fills,
how long the video runs, what the closing line says) and at what the skill refuses. Nothing is rendered.
"""
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "skills" / "run-video" / "scripts"))
import timeline  # noqa: E402

STAGES = [("Ticket in", 0.0, 5.0), ("Read with SOP", 5.0, 12.0), ("Agree tests", 12.0, 20.0),
          ("Run checks", 20.0, 50.0), ("Write report", 50.0, 56.0), ("Show result", 56.0, 60.0)]
CHECKS = [(26.0, "1", "screen"), (31.0, "2", "database"), (38.0, "3", "screen"), (44.0, "4", "database"),
          (49.0, "5", "screen")]


def sample_rows():
    rows = [{"event": "start", "t": 0.0, "ticket": "ITEM-101", "title": "Sales dashboard totals"}]
    events = []
    for name, a, b in STAGES:
        events.append((a, 0, {"event": "stage-start", "stage": name}))
        events.append((b, -1, {"event": "stage-end", "stage": name}))
    events.append((19.0, 0, {"event": "approved"}))
    last = 20.0
    for t, cid, kind in CHECKS:
        events.append((t, 0, {"event": "check", "id": cid, "title": "Check %s" % cid, "kind": kind,
                              "result": "pass", "seconds": t - last}))
        last = t
    events.append((60.0, 1, {"event": "end"}))
    for t, order, row in sorted(events, key=lambda e: (e[0], e[1])):
        row = dict(row)
        row["t"] = t
        rows.append(row)
    return rows


def settings(**over):
    raw = {"recording": "rec.mp4", "run_log": "run.jsonl", "fps": 10,
           "regions": {"run": [0, 0, 960, 1080], "dashboard": [960, 0, 960, 1080]}}
    raw.update(over)
    return timeline.check_settings(raw)


def first_frame(tl, test):
    return next(f for f in tl["frames"] if test(f))


def test_each_stage_pill_shows_its_real_time_once_done():
    tl = timeline.build(sample_rows(), settings(), (1920, 1080))
    last = tl["frames"][-1]
    assert [p[2] for p in last["pills"]] == ["0:05", "0:07", "0:08", "0:30", "0:06", "0:04"]
    assert all(p[3] == "done" for p in last["pills"])
    assert last["clock"] == "1:00"
    # while the run is in its fourth stage, only the first three pills are done
    mid = first_frame(tl, lambda f: f["phase"] == "run" and f["run"] >= 30)
    assert [p[3] for p in mid["pills"]] == ["done", "done", "done", "now", "", ""]
    # a pill gets its tick only when its stage ends, not a moment before
    late = [f for f in tl["frames"] if f["phase"] == "run" and 48.0 <= f["run"] < 50.0]
    assert late and all(f["pills"][3][3] == "now" for f in late)


def test_sheet_rows_fill_when_their_check_finishes():
    tl = timeline.build(sample_rows(), settings(), (1920, 1080))
    for i, (t, cid, _) in enumerate(CHECKS):
        during_run = [f for f in tl["frames"] if f["phase"] == "run"]
        for f in during_run:
            expected = "pass" if f["run"] >= t else "pending"
            assert f["rows"][i][0] == expected, "row %s at run time %s (check finished at %s)" % (cid, f["run"], t)


def test_pacing_holds_stretch_the_beats():
    short = timeline.build(sample_rows(), settings(pacing={"check_hold": 0, "approval_hold": 0}), (1920, 1080))
    long = timeline.build(sample_rows(), settings(pacing={"check_hold": 2.0, "approval_hold": 3.0}), (1920, 1080))
    assert long["duration"] - short["duration"] == pytest.approx(5 * 2.0 + 3.0, abs=0.15)
    # during a hold the run's clock stands still on the check's finish time
    c = long["checks"][2]
    held = [f for f in long["frames"] if c["out"] <= f["t"] < c["out"] + 2.0]
    assert len(held) >= 19 and {f["run"] for f in held} == {c["t"]}


def test_closing_line_says_to_be_measured_without_a_by_hand_number():
    tl = timeline.build(sample_rows(), settings(), (1920, 1080))
    by_hand, with_claude, checks = tl["texts"]["closing"]
    assert by_hand["value"] == "to be measured" and not by_hand["measured"]
    assert with_claude["value"] == "1 min"
    assert checks["value"] == "5 of 5"
    given = timeline.build(sample_rows(), settings(closing={"by_hand": "45 min"}), (1920, 1080))
    assert given["texts"]["closing"][0]["value"] == "45 min"


def test_settings_missing_a_required_key_are_refused():
    with pytest.raises(timeline.RunVideoError, match="run_log"):
        timeline.check_settings({"recording": "rec.mp4"})


def test_settings_file_paths_are_relative_to_the_file(tmp_path):
    (tmp_path / "video.json").write_text(json.dumps({"recording": "a/rec.mp4", "run_log": "run.jsonl"}))
    s = timeline.load_settings(tmp_path / "video.json")
    assert pathlib.Path(s["recording"]) == (tmp_path / "a" / "rec.mp4").resolve()


def test_run_log_with_a_check_before_the_start_is_refused():
    rows = sample_rows()
    check = next(r for r in rows if r["event"] == "check")
    bad = [dict(check, t=0.0)] + rows
    with pytest.raises(timeline.RunVideoError, match="line 1 .* must begin with a start line"):
        timeline.build(bad, settings(), (1920, 1080))


def test_a_long_stage_is_squeezed_to_its_cap():
    tl = timeline.build(sample_rows(), settings(pacing={"stage_max_seconds": 4.0, "check_hold": 0,
                                                        "approval_hold": 0}), (1920, 1080))
    run_stage = [f for f in tl["frames"] if f["phase"] == "run" and 20.0 <= f["run"] < 50.0]
    assert len(run_stage) / tl["fps"] == pytest.approx(4.0, abs=0.15)


def test_run_log_that_goes_back_in_time_is_refused():
    rows = sample_rows()
    rows[3] = dict(rows[3], t=1.0)
    with pytest.raises(timeline.RunVideoError, match="back in time"):
        timeline.build(rows, settings(), (1920, 1080))


# ---- the rerun beat shows a real second run, or nothing

def rerun_rows(results):
    """A rerun log of the same ticket: results maps check id to its result; ids left out were not rerun."""
    rows = [{"event": "start", "t": 0.0, "ticket": "ITEM-101", "title": "Sales dashboard totals"},
            {"event": "stage-start", "stage": "Run checks", "t": 1.0}]
    t = 1.0
    for cid, result in results.items():
        t += 3.0
        rows.append({"event": "check", "t": t, "id": cid, "title": "Check %s" % cid, "kind": "screen",
                     "result": result, "seconds": 3.0})
    rows += [{"event": "stage-end", "stage": "Run checks", "t": t + 1}, {"event": "end", "t": t + 2}]
    return rows


def test_no_rerun_log_means_no_rerun_beat():
    tl = timeline.build(sample_rows(), settings(), (1920, 1080))
    assert tl["beats"]["rerun"] is None
    assert all(f["a"]["rerun"] == 0 for f in tl["frames"])
    # the sheet keeps the run's own results to the last frame
    assert [r[0] for r in tl["frames"][-1]["rows"]] == ["pass"] * 5


def test_rerun_beat_shows_the_rerun_results_not_the_first_run():
    rows = sample_rows()
    for r in rows:
        if r.get("id") == "3":
            r["result"] = "fail"
    tl = timeline.build(rows, settings(), (1920, 1080),
                        rerun_rows(dict([("1", "pass"), ("2", "pass"), ("3", "pass"), ("4", "blocked")])))
    first = first_frame(tl, lambda f: f["phase"] == "end")
    assert [r[0] for r in first["rows"]] == ["pass", "pass", "fail", "pass", "pass"]
    last = tl["frames"][-1]
    assert last["a"]["rerun"] > 0
    assert [r[0] for r in last["rows"]] == ["pass", "pass", "pass", "blocked", "not_rerun"]
    assert tl["texts"]["summary"][0] == "4 of 5 passed" and tl["texts"]["summary_state"] == "fail"
    assert tl["texts"]["rerun_summary"][0] == "3 of 4 passed" and tl["texts"]["rerun_summary_state"] == "blocked"
    assert last["summary"] == 2


def test_rerun_of_another_ticket_is_refused():
    other = rerun_rows({"1": "pass"})
    other[0]["ticket"] = "ITEM-999"
    with pytest.raises(timeline.RunVideoError, match="ITEM-999"):
        timeline.build(sample_rows(), settings(), (1920, 1080), other)


# ---- the summary row never says PASS unless every check passed

def with_results(results):
    rows = [r for r in sample_rows() if r["event"] != "check"]
    checks = [r for r in sample_rows() if r["event"] == "check"]
    keep = []
    for r, res in zip(checks, results):
        keep.append(dict(r, result=res))
    return sorted(rows + keep, key=lambda r: (r["t"], r["event"] == "end"))


@pytest.mark.parametrize("results, cells, word", [
    (["pass"] * 5, "5 of 5 passed", "PASS"),
    (["pass", "pass", "blocked", "pass", "pass"], "4 of 5 passed", "BLOCKED"),
    (["pass", "blocked", "fail", "pass", "pass"], "3 of 5 passed", "FAIL"),
    ([], "No checks ran", "NO CHECKS"),
])
def test_summary_row_verdict(results, cells, word):
    tl = timeline.build(with_results(results), settings(), (1920, 1080))
    summary = tl["texts"]["summary"]
    assert summary[0] == cells and summary[3] == word


# ---- a run that stopped early shows the stages that ran

def test_run_stopped_before_the_last_stages_shows_the_stages_that_ran():
    rows = [r for r in sample_rows() if r["t"] <= 50.0 and r["event"] != "end"]
    rows = [r for r in rows if not (r["event"] == "stage-start" and r["stage"] == "Write report")]
    rows.append({"event": "end", "t": 50.0})
    tl = timeline.build(rows, settings(), (1920, 1080))
    assert [st["label"] for st in tl["stages"]] == ["Ticket in", "Read with SOP", "Agree tests", "Run tests"]
    assert any("Write report" in n and "Show result" in n for n in tl["notes"])


def test_run_log_cut_off_mid_stage_still_makes_a_video_and_says_so():
    rows = [r for r in sample_rows() if r["t"] <= 40.0 and r["event"] != "end"]
    rows = [r for r in rows if not (r["event"] == "stage-end" and r["stage"] == "Run checks")]
    tl = timeline.build(rows, settings(), (1920, 1080))
    assert tl["stages"][-1]["log"] == "Run checks" and tl["stages"][-1]["end"] == 38.0
    assert any("no end line" in n for n in tl["notes"])


# ---- a long run cuts only the footage the video shows

def test_a_two_hour_run_needs_about_as_many_footage_frames_as_the_video_has():
    rows = sample_rows()
    for r in rows:
        r["t"] = r["t"] * 120          # the same run, 120 times longer: 2 hours
        if "seconds" in r:
            r["seconds"] = r["seconds"] * 120
    tl = timeline.build(rows, settings(), (1920, 1080))
    cut = sum((s1 - s0) * rate for s0, s1, rate in tl["footage"])
    assert cut < tl["n"] * 1.05
    assert cut < 7200 * 15 / 50          # far fewer than the whole recording at 15 frames a second
