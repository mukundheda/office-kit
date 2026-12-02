"""The video's timeline: what is on screen in every frame, worked out from the run log and the settings.

Nothing here draws or encodes. make_video.py reads what build() returns, cuts the footage to match and
hands each frame's state to overlay.html. Keeping every time and position here means the footage and the
overlay can never drift apart, and the tests can check the timeline without rendering anything.

Three clocks appear below:
  out  seconds into the finished video
  run  seconds since the run log's start line (the "t" in every log line)
  src  seconds into the screen recording: run + recording_offset
"""
import copy
import json
import math
import pathlib

REQUIRED = ("recording", "run_log")
KINDS = ("screen", "database")
RESULTS = ("pass", "fail", "blocked")

# The six stages the qa-run skill logs, by their exact names, and what each pill says.
QA_STAGES = [("Ticket in", "Ticket in"), ("Read with SOP", "Read with SOP"), ("Agree tests", "Agree tests"),
             ("Run checks", "Run tests"), ("Write report", "Write report"), ("Show result", "Show result")]

DEFAULTS = {
    "recording": None,
    "run_log": None,
    "output": "out/run-video.mp4",
    "recording_offset": 0.0,
    "recording_crop": None,
    "fps": 30,
    "source_fps": 15,
    "title": "Claude ran one QA ticket from start to finish",
    "ticket": {"from": "Ticket {ticket}", "title": None, "items": None},
    "stages": [{"log": log, "label": label} for log, label in QA_STAGES],
    "captions": {},
    "checks": {},
    "regions": {},
    "kind_spot": {"screen": "dashboard", "database": "run"},
    "approval_text": "Test plan approved by you before anything ran",
    "database_chip": "Database open, read only",
    "safety": ["Test login only", "Database read only", "Nothing saved"],
    "closing": {
        "by_hand": None,
        "labels": ["By hand", "With Claude", "Checks passed"],
        "to_be_measured": "to be measured",
    },
    "excel": {
        "file_name": "{ticket} test report.xlsx",
        "app_name": "Excel",
        "columns": ["#", "Test case", "Kind", "Expected", "Result"],
        "kind_names": {"screen": "Screen", "database": "Database"},
        "result_names": {"pass": "PASS", "fail": "FAIL", "blocked": "BLOCKED", "pending": "Pending",
                         "none": "NO CHECKS", "not_rerun": "Not rerun"},
        "findings": "",
        "hint_run": "Filling in as each check finishes",
        "region": None,
        "screenshot": None,
    },
    "rerun": {
        "log": None,
        "text": "Rerun after a fix",
        "subtext": "same ticket, {checks} checks again, {time}",
    },
    "logo": None,
    "colors": {
        "background": "#20262A",
        "raised": "#3D4647",
        "pill": "#2C3337",
        "screen": "#40AA1D",
        "database": "#1978C0",
        "fail": "#C8382E",
        "text": "#F2F4F5",
        "muted": "#8C989F",
        "soft": "#C9D0D4",
        "sheet_bar": "#217346",
    },
    "pacing": {
        "speed": 1.5,
        "stage_min_seconds": 3.0,
        "stage_max_seconds": 12.0,
        "gap_max_seconds": 1.0,
        "title_seconds": 1.5,
        "ticket_card_seconds": 5.0,
        "approval_hold": 3.0,
        "check_hold": 2.5,
        "summary_hold": 1.2,
        "closing_seconds": 6.0,
        "rerun_row_seconds": 0.3,
        "rerun_hold": 3.0,
        "move_seconds": 0.9,
        "max_zoom": 1.8,
    },
    "ffmpeg": None,
}

INTRO_LEAD = 0.6      # title alone before the ticket card opens
LAYOUT_MOVE = 0.9     # the clip shrinking beside the sheet, and the sheet opening up
FADE = 0.45


class RunVideoError(Exception):
    """A plain-language reason the video cannot be made. Shown to the person as is."""


# ---------------------------------------------------------------- settings

def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _rect(x, what):
    if not (isinstance(x, (list, tuple)) and len(x) == 4 and all(_is_num(v) for v in x) and x[2] > 0 and x[3] > 0):
        raise RunVideoError("%s must be [x, y, width, height] in recording pixels, got %r" % (what, x))
    return [float(v) for v in x]


def check_settings(raw):
    """Merge the person's settings over the defaults and refuse anything the video cannot use."""
    if not isinstance(raw, dict):
        raise RunVideoError("the settings file must hold one JSON object")
    unknown = [k for k in raw if not k.startswith("_") and k not in DEFAULTS]
    if unknown:
        raise RunVideoError("unknown setting(s): %s. Check the spelling against settings.example.json"
                            % ", ".join(sorted(unknown)))
    missing = [k for k in REQUIRED if not raw.get(k)]
    if missing:
        raise RunVideoError("missing required setting(s): %s" % ", ".join(missing))
    s = _merge(DEFAULTS, {k: v for k, v in raw.items() if not k.startswith("_")})
    for k, v in s["pacing"].items():
        if not _is_num(v) or v < 0:
            raise RunVideoError("pacing.%s must be a number, 0 or more (got %r)" % (k, v))
    if s["pacing"]["speed"] <= 0:
        raise RunVideoError("pacing.speed must be more than 0")
    if s["pacing"]["max_zoom"] < 1:
        raise RunVideoError("pacing.max_zoom must be 1 or more")
    for k in ("fps", "source_fps"):
        if not _is_num(s[k]) or s[k] <= 0:
            raise RunVideoError("%s must be a number above 0" % k)
    if not _is_num(s["recording_offset"]):
        raise RunVideoError("recording_offset must be a number of seconds")
    for k, v in s["colors"].items():
        if not (isinstance(v, str) and v.startswith("#") and len(v) in (4, 7)):
            raise RunVideoError("colors.%s must be a colour like #20262A (got %r)" % (k, v))
    for name, r in s["regions"].items():
        s["regions"][name] = _rect(r, "regions.%s" % name)
    if s["recording_crop"] is not None:
        s["recording_crop"] = _rect(s["recording_crop"], "recording_crop")
    if s["excel"]["region"] is not None:
        s["excel"]["region"] = _rect(s["excel"]["region"], "excel.region")
    if s["stages"] is not None:
        if not isinstance(s["stages"], list) or not s["stages"]:
            raise RunVideoError("stages must be a list of {\"log\": ..., \"label\": ...}")
        for i, st in enumerate(s["stages"]):
            if isinstance(st, str):
                st = {"log": st}
                s["stages"][i] = st
            if not isinstance(st, dict) or not st.get("log"):
                raise RunVideoError("stages[%d] needs a \"log\" name, the stage name the run log uses" % i)
    for cid, c in s["checks"].items():
        if not isinstance(c, dict):
            raise RunVideoError("checks.%s must be an object like {\"expected\": \"244\"}" % cid)
    if not isinstance(s["safety"], list):
        raise RunVideoError("safety must be a list of short lines")
    if "enabled" in s["rerun"]:
        raise RunVideoError("rerun.enabled is no longer used: the rerun beat appears when rerun.log points at "
                            "the run log of the rerun")
    labels = s["closing"]["labels"]
    if not (isinstance(labels, list) and len(labels) == 3):
        raise RunVideoError("closing.labels must be three words: by hand, with Claude, checks passed")
    return s


def load_settings(path):
    """Read a settings file. Paths inside it are relative to the file's own folder."""
    path = pathlib.Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RunVideoError("settings file not found: %s" % path)
    except ValueError as e:
        raise RunVideoError("settings file is not valid JSON (%s): %s" % (path.name, e))
    s = check_settings(raw)
    base = path.resolve().parent
    for key in ("recording", "run_log", "output", "logo"):
        if s.get(key):
            s[key] = str((base / s[key]).resolve())
    if s["excel"]["screenshot"]:
        s["excel"]["screenshot"] = str((base / s["excel"]["screenshot"]).resolve())
    if s["rerun"]["log"]:
        s["rerun"]["log"] = str((base / s["rerun"]["log"]).resolve())
    return s


# ---------------------------------------------------------------- run log

def read_run_log(path):
    path = pathlib.Path(path)
    if not path.exists():
        raise RunVideoError("run log not found: %s" % path)
    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                raise RunVideoError("run log line %d is not JSON: %s" % (n, line[:80]))
    return rows


def parse_run(rows):
    """Check the run log hangs together and pull out stages, checks, approval and end time."""
    if not rows:
        raise RunVideoError("the run log is empty")
    first = rows[0].get("event") if isinstance(rows[0], dict) else None
    if first != "start":
        raise RunVideoError("line 1 of the run log is %r, but a run log must begin with a start line"
                            % (first or "not an event"))
    run = {"ticket": str(rows[0].get("ticket") or ""), "title": str(rows[0].get("title") or ""),
           "stages": [], "checks": [], "approved": None, "end": None, "notes": []}
    open_stage = None
    last_t = 0.0
    seen_ids = set()
    for n, r in enumerate(rows, 1):
        ev, t = r.get("event"), r.get("t")
        if not _is_num(t):
            raise RunVideoError("run log line %d has no time (\"t\")" % n)
        t = float(t)
        if t < last_t - 1e-6:
            raise RunVideoError("run log line %d goes back in time (%.2f s after %.2f s)" % (n, t, last_t))
        last_t = t
        if run["end"] is not None:
            raise RunVideoError("run log line %d comes after the end line" % n)
        if ev == "start":
            if n != 1:
                raise RunVideoError("run log line %d is a second start; one file holds one run" % n)
        elif ev == "stage-start":
            name = r.get("stage")
            if not name:
                raise RunVideoError("run log line %d: stage-start without a stage name" % n)
            if open_stage is not None:
                raise RunVideoError("run log line %d starts %r while %r is still running; the video shows one "
                                    "stage at a time" % (n, name, open_stage[0]))
            if any(s["log"] == name for s in run["stages"]):
                raise RunVideoError("run log line %d starts stage %r a second time" % (n, name))
            open_stage = (name, t)
        elif ev == "stage-end":
            name = r.get("stage")
            if open_stage is None or open_stage[0] != name:
                raise RunVideoError("run log line %d ends stage %r, which is not running" % (n, name))
            run["stages"].append({"log": name, "start": open_stage[1], "end": t})
            open_stage = None
        elif ev == "approved":
            if run["approved"] is None:
                run["approved"] = t
        elif ev == "check":
            cid = str(r.get("id", "")).strip()
            if not cid or not r.get("title"):
                raise RunVideoError("run log line %d: a check needs an id and a title" % n)
            if cid in seen_ids:
                raise RunVideoError("run log line %d repeats check id %s" % (n, cid))
            seen_ids.add(cid)
            if r.get("kind") not in KINDS:
                raise RunVideoError("run log line %d: check kind must be screen or database" % n)
            if r.get("result") not in RESULTS:
                raise RunVideoError("run log line %d: check result must be pass, fail or blocked" % n)
            secs = r.get("seconds")
            secs = float(secs) if _is_num(secs) and secs >= 0 else 0.0
            run["checks"].append({"id": cid, "title": str(r["title"]), "kind": r["kind"], "result": r["result"],
                                  "t": t, "seconds": min(secs, t), "note": str(r.get("note") or "")})
        elif ev == "end":
            if open_stage is not None:
                raise RunVideoError("run log ends while stage %r is still running" % open_stage[0])
            run["end"] = t
        else:
            raise RunVideoError("run log line %d has an unknown event %r" % (n, ev))
    if run["end"] is None:
        # the run stopped early: show what ran, up to the last moment in the log
        run["end"] = last_t
        if open_stage is not None:
            run["stages"].append({"log": open_stage[0], "start": open_stage[1], "end": last_t})
            run["notes"].append("the run log has no end line: stage %r is cut off at %s, where the log stops"
                                % (open_stage[0], fmt_clock(last_t)))
        else:
            run["notes"].append("the run log has no end line: the video ends at %s, where the log stops"
                                % fmt_clock(last_t))
    if not run["stages"]:
        raise RunVideoError("the run log has no stages")
    if run["end"] <= 0:
        raise RunVideoError("the run log's end comes at 0 seconds; nothing to show")
    return run


# ---------------------------------------------------------------- time

def fmt_clock(sec):
    sec = int(max(0, math.floor(sec + 1e-6)))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def fmt_long(sec):
    sec = int(round(max(0, sec)))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    if h:
        return "%d h %d min" % (h, m)
    if m:
        return "%d min %d s" % (m, s) if s else "%d min" % m
    return "%d s" % s


def ease(u):
    """Ease in and out (cubic), 0 to 1."""
    u = max(0.0, min(1.0, u))
    return 4 * u * u * u if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def window(t, on, off, fade=FADE):
    """1 between on and off, with soft edges of `fade` seconds."""
    if t < on or t >= off:
        return 0.0
    return ease(min((t - on) / fade if fade else 1, (off - t) / fade if fade else 1, 1.0))


class Pace:
    """Maps the run's clock onto the video's clock: stages play faster or slower, holds freeze the footage."""

    def __init__(self, run, stage_cfg, pacing):
        self.pieces = []           # (out0, out1, run0, run1)
        spans = []
        cursor = 0.0
        for st in sorted(run["stages"], key=lambda s: s["start"]):
            if st["start"] > cursor:
                spans.append((cursor, st["start"], self._rate(st["start"] - cursor, pacing["speed"], 0,
                                                              pacing["gap_max_seconds"])))
            cfg = stage_cfg.get(st["log"], {})
            spans.append((st["start"], st["end"], self._rate(
                st["end"] - st["start"], cfg.get("speed", pacing["speed"]),
                cfg.get("min_seconds", pacing["stage_min_seconds"]),
                cfg.get("max_seconds", pacing["stage_max_seconds"]) or None)))
            cursor = st["end"]
        if run["end"] > cursor:
            spans.append((cursor, run["end"], self._rate(run["end"] - cursor, pacing["speed"], 0,
                                                         pacing["gap_max_seconds"])))
        holds = {}
        if run["approved"] is not None and pacing["approval_hold"] > 0:
            holds[run["approved"]] = holds.get(run["approved"], 0) + pacing["approval_hold"]
        for c in run["checks"]:
            if pacing["check_hold"] > 0:
                holds[c["t"]] = holds.get(c["t"], 0) + pacing["check_hold"]
        self.holds = holds
        cuts = sorted(set([0.0, run["end"]] + [a for a, _, _ in spans] + [b for _, b, _ in spans] + list(holds)))
        out = 0.0
        for i, x in enumerate(cuts):
            if x in holds:
                self.pieces.append((out, out + holds[x], x, x))
                out += holds[x]
            if i + 1 < len(cuts):
                y = cuts[i + 1]
                rate = next((r for a, b, r in spans if a <= (x + y) / 2 <= b), pacing["speed"])
                d = (y - x) / rate if rate else 0.0
                self.pieces.append((out, out + d, x, y))
                out += d
        self.length = out
        self.end = run["end"]

    @staticmethod
    def _rate(real, speed, lo, hi):
        if real <= 0:
            return speed
        d = real / speed
        if hi is not None:
            d = min(d, hi)
        d = max(d, lo)
        if d <= 0:
            return 1e9
        return real / d

    def run_at(self, out):
        for o0, o1, r0, r1 in self.pieces:
            if o0 <= out < o1:
                return r0 if r0 == r1 else r0 + (out - o0) / (o1 - o0) * (r1 - r0)
        return self.end if out >= self.length else 0.0

    def out_at(self, run_t):
        """The first moment of the video showing this run time (the start of a hold, if there is one)."""
        for o0, o1, r0, r1 in self.pieces:
            if r0 <= run_t <= r1:
                return o0 if r1 == r0 else o0 + (run_t - r0) / (r1 - r0) * (o1 - o0)
        return self.length


class Smooth:
    """Eases a list of numbers towards a target that can change at any frame."""

    def __init__(self, seconds):
        self.d = seconds
        self.frm = self.to = None
        self.t0 = 0.0

    def at(self, t, target):
        target = list(target)
        if self.to is None:
            self.frm = self.to = target
            self.t0 = t
        elif target != self.to:
            self.frm = self.value(t)
            self.to = target
            self.t0 = t
        return self.value(t)

    def value(self, t):
        u = ease((t - self.t0) / self.d) if self.d else 1.0
        return [a + (b - a) * u for a, b in zip(self.frm, self.to)]


# ---------------------------------------------------------------- the timeline

def _view_for(rect, base, max_zoom):
    """The part of the recording the clip shows so that `rect` sits in the middle, zoomed in."""
    bx, by, bw, bh = base
    if rect is None:
        return list(base)
    x, y, w, h = rect
    z = min(max_zoom, bw / (w * 1.6), bh / (h * 1.6))
    z = max(1.0, z)
    vw, vh = bw / z, bh / z
    cx = min(max(x + w / 2, bx + vw / 2), bx + bw - vw / 2)
    cy = min(max(y + h / 2, by + vh / 2), by + bh - vh / 2)
    return [cx - vw / 2, cy - vh / 2, vw, vh]


def _base_view(crop, rec_size):
    """The crop widened (or heightened) to 16:9 around its middle, so the clip box is always filled the same way."""
    x, y, w, h = crop or [0.0, 0.0, float(rec_size[0]), float(rec_size[1])]
    if w / h > 16 / 9:
        nh = w * 9 / 16
        return [x, y - (nh - h) / 2, w, nh]
    nw = h * 16 / 9
    return [x - (nw - w) / 2, y, nw, h]


def _mid_check(checks):
    """Run time 60% of the way through the 4th check (or the last one), when earlier rows are already filled."""
    c = checks[min(3, len(checks) - 1)]
    return c["begin"] + 0.6 * (c["t"] - c["begin"])


def verdict(results):
    """One word for a set of check results: a fail beats a blocked check, a blocked check beats a pass,
    and no checks at all is never a pass."""
    results = list(results)
    if not results:
        return "none"
    if "fail" in results:
        return "fail"
    if "blocked" in results:
        return "blocked"
    return "pass"


def _summary_cells(checks, seconds, findings, names):
    n = len(checks)
    passed = sum(1 for c in checks if c["result"] == "pass")
    v = verdict(c["result"] for c in checks)
    first = "%d of %d passed" % (passed, n) if n else "No checks ran"
    return [first, fmt_long(seconds), findings, names.get(v, v.upper())], v


def build(rows, settings, rec_size=(1920, 1080), rerun_rows=None):
    """Everything the renderer needs, frame by frame. `rows` are the run log lines; `rerun_rows` are the
    lines of the rerun's log, when there is one (the rerun beat appears only then)."""
    s = settings
    p = s["pacing"]
    run = parse_run(rows)
    notes = list(run["notes"])
    log_names = [st["log"] for st in run["stages"]]
    by_log = {st["log"]: st for st in run["stages"]}
    cfg_stages = s["stages"] or [{"log": n} for n in log_names]
    missing = [n for n in log_names if n not in [st["log"] for st in cfg_stages]]
    if missing:
        raise RunVideoError("the run log has stage(s) with no pill in settings.stages: %s. The stages are: %s"
                            % (", ".join(missing), ", ".join(st["log"] for st in cfg_stages)))
    not_run = [st["log"] for st in cfg_stages if st["log"] not in by_log]
    if not_run:
        notes.append("stage(s) not in the run log, left out of the pills: %s (the run stopped early?)"
                     % ", ".join(not_run))
        cfg_stages = [st for st in cfg_stages if st["log"] in by_log]
    stage_cfg = {st["log"]: st for st in cfg_stages}
    for c in run["checks"]:
        c["expected"] = str(s["checks"].get(c["id"], {}).get("expected", c["note"]))
    regions = s["regions"]

    def region(spec, what):
        if spec is None:
            return None
        if isinstance(spec, str):
            if spec not in regions:
                return None
            return regions[spec]
        return _rect(spec, what)

    pace = Pace(run, stage_cfg, p)
    fps = float(s["fps"])
    card_in = INTRO_LEAD
    card_out = card_in + p["ticket_card_seconds"]
    run0 = card_out + p["title_seconds"]                       # the run's clock starts here
    run_end = run0 + pace.length
    fin = run_end + p["summary_hold"]
    closing_on = fin + LAYOUT_MOVE + 0.3
    rerun_on = closing_on + p["closing_seconds"]
    n_checks = len(run["checks"])
    rerun = None
    if rerun_rows is not None:
        rerun = parse_run(rerun_rows)
        if rerun["ticket"] != run["ticket"]:
            raise RunVideoError("the rerun log is for ticket %r, not %r" % (rerun["ticket"], run["ticket"]))
        ids = [c["id"] for c in run["checks"]]
        extra = [c["id"] for c in rerun["checks"] if c["id"] not in ids]
        if extra:
            raise RunVideoError("the rerun log has check id(s) the first run does not: %s. The rerun beat refills "
                                "the same sheet, so both runs need the same check ids" % ", ".join(extra))
        notes.extend("rerun: " + n for n in rerun["notes"])
    has_rerun = rerun is not None and n_checks > 0
    if has_rerun:
        total = rerun_on + 0.6 + (len(rerun["checks"]) + 1) * p["rerun_row_seconds"] + p["rerun_hold"]
    else:
        total = rerun_on
    n_frames = int(math.ceil(total * fps))

    def out_of(run_t):
        return run0 + pace.out_at(run_t)

    # the footage the video needs: for each stretch that plays, only as many frames per second as it shows
    off = s["recording_offset"]
    footage = []
    for o0, o1, r0, r1 in pace.pieces:
        if r1 > r0 and o1 > o0:
            rate = min(float(s["source_fps"]), fps * (o1 - o0) / (r1 - r0))
            footage.append([round(r0 + off, 3), round(r1 + off, 3), round(rate, 4)])
    if not footage:
        footage.append([off, off, float(s["source_fps"])])

    checks = run["checks"]
    for i, c in enumerate(checks):
        c["n"] = i + 1
        c["out"] = round(out_of(c["t"]), 3)
        c["hold_end"] = c["out"] + (pace.holds.get(c["t"], 0) if p["check_hold"] > 0 else 0)
        c["begin"] = c["t"] - c["seconds"]
        cc = s["checks"].get(c["id"], {})
        spot = cc.get("spot", s["kind_spot"].get(c["kind"]))
        c["spot"] = region(spot, "checks.%s.spot" % c["id"])
        c["caption"] = str(s["captions"].get(c["id"], cc.get("caption", c["title"])))
    approved_out = out_of(run["approved"]) if run["approved"] is not None else None

    pills = []
    for i, st in enumerate(cfg_stages):
        lg = by_log[st["log"]]
        pills.append({"label": str(st.get("label") or st["log"]), "log": st["log"],
                      "start": lg["start"], "end": lg["end"], "seconds": round(lg["end"] - lg["start"], 2),
                      "done_out": round(out_of(lg["end"]), 3),
                      "spot": region(st.get("spot"), "stages[%d].spot" % i),
                      "caption": s["captions"].get(st["log"], s["captions"].get(st.get("label") or "", st.get("caption")))})

    base = _base_view(s["recording_crop"], rec_size)
    cam = Smooth(p["move_seconds"])
    hole_rect = Smooth(p["move_seconds"])
    alphas = Smooth(min(0.5, p["move_seconds"]) or 0.0)
    xrow = Smooth(0.35)
    last_rect = [base[0] + base[2] * 0.4, base[1] + base[3] * 0.4, base[2] * 0.2, base[3] * 0.2]
    last_view = list(base)
    last_kind = "screen"
    last_row = 0.0
    cap_key, cap_since = None, 0.0
    frames = []
    passed = sum(1 for c in checks if c["result"] == "pass")
    refill_at, rerun_result = {}, {}
    if has_rerun:
        for k, rc in enumerate(sorted(rerun["checks"], key=lambda c: c["t"])):
            refill_at[rc["id"]] = rerun_on + 0.6 + k * p["rerun_row_seconds"]
            rerun_result[rc["id"]] = rc["result"]
        rerun_done = rerun_on + 0.6 + len(rerun["checks"]) * p["rerun_row_seconds"]
        for c in checks:
            if c["id"] not in refill_at:
                refill_at[c["id"]] = rerun_done
                rerun_result[c["id"]] = "not_rerun"
    for i in range(n_frames):
        t = i / fps
        phase = "intro" if t < run0 else ("run" if t < fin else "end")
        run_t = 0.0 if t < run0 else min(pace.run_at(t - run0), run["end"])
        src = run_t + s["recording_offset"]

        # where the spotlight is: on a check's region, on the sheet's row, on a stage's region, or nowhere
        target, caption = ("dim", None), None
        if phase == "run":
            held = next((c for c in checks if c["out"] <= t < c["hold_end"]), None)
            running = next((c for c in checks if c["begin"] <= run_t < c["t"]), None)
            stage = next((pl for pl in pills if pl["start"] <= run_t < pl["end"]), None)
            if held:
                target, caption = ("row", held), held
            elif running:
                target, caption = (("rect", running) if running["spot"] else ("none", None)), running
            elif stage and stage["spot"]:
                target = ("rect", stage)
            else:
                target = ("none", None)
            if caption is None and stage and stage["caption"]:
                caption = {"n": pills.index(stage) + 1, "kind": "stage", "caption": str(stage["caption"])}
        elif phase == "end":
            target = ("dim", None)

        kind, obj = target
        if kind == "rect":
            last_rect = list(obj["spot"])
            last_view = _view_for(obj["spot"], base, p["max_zoom"])
            last_kind = obj.get("kind", "screen")
            a_target = [1.0, 1.0, 0.0, 1.0 if obj.get("kind") == "database" else 0.0]   # veil, hole, sheet, db chip
        elif kind == "row":
            last_row = float(obj["n"] - 1)
            last_kind = obj["kind"]
            a_target = [1.0, 0.0, 1.0, 1.0 if obj["kind"] == "database" else 0.0]
        elif kind == "dim":
            a_target = [1.0, 0.0, 0.0, 0.0]
        else:
            last_view = list(base)
            a_target = [0.0, 0.0, 0.0, 0.0]
        view = cam.at(t, last_view)
        hole = hole_rect.at(t, last_rect)
        veil, hole_a, sheet_a, chip_a = alphas.at(t, a_target)
        row_pos = xrow.at(t, [last_row])[0]

        key = None if caption is None else (caption["n"], caption["caption"])
        if key != cap_key:
            cap_key, cap_since = key, t

        # stage pills: green fills the pill, then runs along the link to the next one
        pill_state = []
        for pl in pills:
            a, b = pl["start"], pl["end"]
            if phase == "intro":
                q = -1.0
            elif b > a:
                q = (run_t - a) / (b - a)
            else:
                q = 1.0 if run_t >= a else -1.0
            fill = max(0.0, min(1.0, q / 0.92))
            link = max(0.0, min(1.0, (q - 0.92) / 0.08))
            clock = fmt_clock(min(max(run_t - a, 0), b - a)) if q >= 0 else ""
            state = "done" if q >= 1 else ("now" if q >= 0 else "")
            pill_state.append([round(fill, 4), round(link, 4), clock, state,
                               round(t - pl["done_out"], 3) if state == "done" else -1])

        # the sheet: one row per check, filled the moment the check finishes
        held_now = next((c for c in checks if c["out"] <= t < c["hold_end"]), None) if phase == "run" else None
        rows_state = []
        for c in checks:
            if has_rerun and t >= rerun_on:
                refill = refill_at[c["id"]]
                st = rerun_result[c["id"]] if t >= refill else "pending"
                age = t - refill
            else:
                st = c["result"] if t >= c["out"] else "pending"
                age = t - c["out"]
            if held_now is not None:
                now = c is held_now
            else:
                now = phase == "run" and c["begin"] <= run_t < c["t"]
            rows_state.append([st, round(age, 3), 1 if now else 0])

        f = {
            "t": round(t, 4),
            "phase": phase,
            "run": round(run_t, 3),
            "src": round(src, 3),
            "clock": fmt_clock(run_t),
            "lay_run": round(ease((t - run0) / LAYOUT_MOVE), 4),
            "lay_fin": round(ease((t - fin) / LAYOUT_MOVE), 4),
            "view": [round(v, 2) for v in view],
            "hole": [round(v, 2) for v in hole],
            "veil": round(veil, 3), "hole_a": round(hole_a, 3), "sheet_a": round(sheet_a, 3), "chip_a": round(chip_a, 3),
            "row_pos": round(row_pos, 3), "spot_kind": last_kind,
            "caption": None if caption is None else {"n": caption["n"], "kind": caption["kind"],
                                                     "text": caption["caption"], "age": round(t - cap_since, 3)},
            "pills": pill_state,
            "rows": rows_state,
            "summary": (2 if has_rerun and t >= rerun_done else (0 if has_rerun and t >= rerun_on else 1))
            if t >= run_end else 0,
            "a": {
                "title": round(max(window(t, -1, card_in), window(t, card_out, run0 + 0.2)), 3),
                "card": round(window(t, card_in, card_out, 0.5), 3),
                "toast": round(window(t, approved_out, approved_out + p["approval_hold"] + 1.0, 0.4), 3)
                if approved_out is not None else 0,
                "safety": round(window(t, run0, fin + 0.3, 0.5), 3),
                "closing": round(window(t, closing_on, total + 1, 0.6), 3),
                "rerun": round(window(t, rerun_on, total + 1, 0.4), 3) if has_rerun else 0,
            },
        }
        frames.append(f)

    ticket = run["ticket"]
    names = s["excel"]["result_names"]
    summary, summary_state = _summary_cells(checks, run["end"], str(s["excel"]["findings"] or ""), names)
    rerun_summary, rerun_state = (_summary_cells(rerun["checks"], rerun["end"], "", names) if has_rerun
                                  else (None, None))
    fill = {"ticket": ticket, "checks": len(rerun["checks"]) if has_rerun else n_checks,
            "time": fmt_long(rerun["end"]) if has_rerun else ""}
    items = s["ticket"]["items"] or [c["title"] for c in checks]
    by_hand = s["closing"]["by_hand"]
    texts = {
        "title": s["title"],
        "card_from": str(s["ticket"]["from"]).format(**fill),
        "card_title": s["ticket"]["title"] or run["title"],
        "card_items": [str(x) for x in items],
        "approval": s["approval_text"],
        "database_chip": str(s["database_chip"] or ""),
        "safety": [str(x) for x in s["safety"]],
        "sheet_name": str(s["excel"]["file_name"]).format(**fill),
        "sheet_app": s["excel"]["app_name"],
        "columns": s["excel"]["columns"],
        "kind_names": s["excel"]["kind_names"],
        "result_names": s["excel"]["result_names"],
        "hint_run": s["excel"]["hint_run"],
        "summary": summary,
        "summary_state": summary_state,
        "rerun_summary": rerun_summary,
        "rerun_summary_state": rerun_state,
        "closing": [
            {"label": s["closing"]["labels"][0],
             "value": str(by_hand) if by_hand not in (None, "") else s["closing"]["to_be_measured"],
             "measured": by_hand not in (None, "")},
            {"label": s["closing"]["labels"][1], "value": fmt_long(run["end"]), "measured": True},
            {"label": s["closing"]["labels"][2], "value": "%d of %d" % (passed, n_checks), "measured": True},
        ],
        "rerun": s["rerun"]["text"],
        "rerun_sub": str(s["rerun"]["subtext"]).format(**fill),
    }
    beats = {
        "ticket_card": round((card_in + card_out) / 2, 3),
        "run_start": round(run0, 3),
        "approved": round(approved_out + 1.0, 3) if approved_out is not None else None,
        "checks_running": round(out_of(_mid_check(checks)) if checks else run0 + 3, 3),
        "row_filled": round(checks[min(1, n_checks - 1)]["out"] + 1.0, 3) if checks else None,
        "summary": round(run_end, 3),
        "closing": round(closing_on + 1.5, 3),
        "rerun": round(min(total - 0.5, rerun_done + 0.5), 3) if has_rerun else None,
        "end": round(total, 3),
    }
    return {
        "fps": fps,
        "n": n_frames,
        "duration": round(total, 3),
        "rec_size": list(rec_size),
        "base_view": [round(v, 2) for v in base],
        "ticket": ticket,
        "run_seconds": run["end"],
        "notes": notes,
        "footage": footage,
        "stages": [{k: pl[k] for k in ("label", "log", "start", "end", "seconds", "done_out")} for pl in pills],
        "checks": [{k: c[k] for k in ("n", "id", "title", "kind", "result", "expected", "t", "out", "caption")}
                   for c in checks],
        "beats": beats,
        "texts": texts,
        "colors": s["colors"],
        "excel_region": s["excel"]["region"],
        "frames": frames,
    }
