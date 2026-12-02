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


def test_run_log_without_an_end_is_refused():
    rows = [r for r in sample_rows() if r["event"] != "end"]
    with pytest.raises(timeline.RunVideoError, match="end"):
        timeline.build(rows, settings(), (1920, 1080))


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
