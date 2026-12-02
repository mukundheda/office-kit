"""Make the run video: a screen recording of a QA run plus its run log, in the agreed design.

Usage:
    python make_video.py <settings.json>              render the video
    python make_video.py <settings.json> --check      check the settings and run log, print the plan, render nothing
                                                      (works without ffmpeg or the recording)
    python make_video.py <settings.json> --stills     render one picture per beat (ticket card, checks, closing...)
    python make_video.py <settings.json> --keep       keep the work folder (footage frames) after rendering

Needs: Python 3.10 or newer (the code also runs on 3.9), ffmpeg (on PATH, or "ffmpeg" in the settings),
and Playwright for Python with Chromium:
    pip install playwright
    python -m playwright install chromium
"""
import argparse
import bisect
import json
import pathlib
import re
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import timeline as tlm  # noqa: E402

W, H = 1920, 1080


def find_ffmpeg(settings):
    exe = settings.get("ffmpeg") or shutil.which("ffmpeg")
    if not exe or (not pathlib.Path(exe).exists() and not shutil.which(exe)):
        raise tlm.RunVideoError("ffmpeg was not found. Install it (on Windows: winget install Gyan.FFmpeg) and open "
                                "a new terminal, or put its full path in the settings as \"ffmpeg\".")
    return exe


def probe(ffmpeg, path):
    """Size and length of the recording, read from ffmpeg's own report (no ffprobe needed)."""
    if not pathlib.Path(path).exists():
        raise tlm.RunVideoError("recording not found: %s" % path)
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    info = r.stderr
    m = re.search(r"Video:.*?[, ](\d{2,5})x(\d{2,5})\b", info)
    d = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", info)
    if not m:
        raise tlm.RunVideoError("ffmpeg could not read a video stream from %s" % path)
    dur = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)) if d else None
    return (int(m.group(1)), int(m.group(2))), dur


def extract_frames(ffmpeg, rec, rec_size, rec_dur, footage, folder):
    """Cut only the frames the video shows: for each stretch of the run that plays, as many frames per
    second as that stretch needs (a stretch played 20 times faster needs 20 times fewer). Returns a sorted
    list of (recording seconds, file)."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("p*.jpg"):
        old.unlink()
    width = min(rec_size[0], 2560)
    width -= width % 2
    last = max(0.0, (rec_dur or 1e9) - 0.05)
    shots = []
    for k, (s0, s1, rate) in enumerate(footage):
        s0, s1 = min(max(0.0, s0), last), min(max(0.0, s1), last)
        length = max(s1 - s0, 1.0 / rate)
        pattern = folder / ("p%04d_%%06d.jpg" % k)
        subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", "%.3f" % s0, "-i", str(rec), "-t", "%.3f" % (length + 1.0 / rate),
                        "-vf", "fps=%.4f,scale=%d:-2" % (rate, width), "-q:v", "2", str(pattern)], check=True)
        for f in sorted(folder.glob("p%04d_*.jpg" % k)):
            j = int(f.stem.split("_")[1]) - 1
            shots.append((s0 + j / rate, f))
    if not shots:
        raise tlm.RunVideoError("no frames came out of the recording; check recording_offset")
    shots.sort(key=lambda x: x[0])
    return shots


def attach_frames(tl, shots):
    """Give every frame of the video the cut frame nearest its moment in the recording."""
    times = [x[0] for x in shots]
    for f in tl["frames"]:
        i = bisect.bisect_left(times, f["src"])
        if i > 0 and (i == len(times) or f["src"] - times[i - 1] <= times[i] - f["src"]):
            i -= 1
        f["img"] = shots[min(i, len(shots) - 1)][1].as_uri()


def plan_text(tl, settings, rec_size, rec_dur):
    lines = ["Ticket %s: %d stages, %d checks, run took %s" % (tl["ticket"], len(tl["stages"]), len(tl["checks"]),
                                                              tlm.fmt_long(tl["run_seconds"]))]
    if rec_dur is None:
        lines.append("Recording not read (plan only); the run starts %.1f s into it" % settings["recording_offset"])
    else:
        lines.append("Recording %dx%d, %s long; run starts %.1f s into it" % (
            rec_size[0], rec_size[1], tlm.fmt_long(rec_dur), settings["recording_offset"]))
    lines.append("Video: %.1f s at %g fps (%d frames)" % (tl["duration"], tl["fps"], tl["n"]))
    for st in tl["stages"]:
        lines.append("  stage %-22s %6.1f s real, done at %5.1f s in the video" % (st["label"], st["seconds"], st["done_out"]))
    for c in tl["checks"]:
        lines.append("  check %-3s %-8s %-7s row fills at %5.1f s: %s" % (c["id"], c["kind"], c["result"], c["out"], c["title"]))
    lines.append("Summary row: " + " / ".join(x for x in tl["texts"]["summary"] if x))
    lines.append("Closing line: " + " / ".join("%s %s" % (c["label"], c["value"]) for c in tl["texts"]["closing"]))
    if tl["texts"]["rerun_summary"]:
        lines.append("Rerun beat: " + " / ".join(x for x in tl["texts"]["rerun_summary"] if x))
    else:
        lines.append("Rerun beat: none (no rerun.log in the settings)")
    for n in tl["notes"]:
        lines.append("Note: " + n)
    return "\n".join(lines)


def render(tl, out_path, ffmpeg, stills=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise tlm.RunVideoError("Playwright is not installed. Run: pip install playwright, then "
                                "python -m playwright install chromium")
    page_url = (HERE / "overlay.html").as_uri()
    enc = None
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if stills is None:
        enc = subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "image2pipe", "-c:v", "png", "-framerate", str(tl["fps"]),
                                "-i", "-", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                                "-movflags", "+faststart", str(out_path)], stdin=subprocess.PIPE)
    written = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H})
        page.goto(page_url)
        page.evaluate("tl => window.setup(tl)", tl)
        frames = range(tl["n"]) if stills is None else [i for _, i in stills]
        t0 = time.time()
        for k, i in enumerate(frames):
            page.evaluate("i => window.render(i)", i)
            if stills is None:
                enc.stdin.write(page.screenshot(type="png"))
                if k % 150 == 0:
                    print("  frame %d of %d (%.0f s so far)" % (k, tl["n"], time.time() - t0), flush=True)
            else:
                path = out_path.parent / ("%s-%s.png" % (out_path.stem, stills[k][0]))
                page.screenshot(path=str(path))
                written.append(path)
        browser.close()
    if enc:
        enc.stdin.close()
        if enc.wait() != 0:
            raise tlm.RunVideoError("ffmpeg could not encode the video")
        written.append(out_path)
    return written


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Make the run video from a recording and a run log.")
    ap.add_argument("settings")
    ap.add_argument("--check", action="store_true", help="check inputs and print the plan, render nothing")
    ap.add_argument("--stills", action="store_true", help="render one picture per beat instead of the video")
    ap.add_argument("--keep", action="store_true", help="keep the work folder of footage frames")
    a = ap.parse_args(argv)
    try:
        s = tlm.load_settings(a.settings)
        rows = tlm.read_run_log(s["run_log"])
        rerun_rows = tlm.read_run_log(s["rerun"]["log"]) if s["rerun"]["log"] else None
        if a.check:
            # the plan needs neither ffmpeg nor the recording; they are read only if both are there
            rec_size, rec_dur = (1920, 1080), None
            try:
                rec_size, rec_dur = probe(find_ffmpeg(s), s["recording"])
            except tlm.RunVideoError as e:
                print("Note: %s" % e)
        else:
            ffmpeg = find_ffmpeg(s)
            rec_size, rec_dur = probe(ffmpeg, s["recording"])
        tl = tlm.build(rows, s, rec_size, rerun_rows)
        print(plan_text(tl, s, rec_size, rec_dur))
        srcs = [f["src"] for f in tl["frames"]]
        if rec_dur is not None and max(srcs) > rec_dur + 0.5:
            print("Note: the run log goes %.1f s past the end of the recording; the last frame is held."
                  % (max(srcs) - rec_dur))
        if min(srcs) < 0:
            print("Note: the run starts before the recording does; check recording_offset.")
        if s["logo"] and not pathlib.Path(s["logo"]).exists():
            raise tlm.RunVideoError("logo file not found: %s" % s["logo"])
        if s["excel"]["screenshot"] and not pathlib.Path(s["excel"]["screenshot"]).exists():
            raise tlm.RunVideoError("excel.screenshot file not found: %s" % s["excel"]["screenshot"])
        if a.check:
            return 0
        out_path = pathlib.Path(s["output"])
        work = out_path.parent / (out_path.stem + "-work")
        print("Cutting footage frames...")
        shots = extract_frames(ffmpeg, s["recording"], rec_size, rec_dur, tl["footage"], work)
        print("  %d frames cut from the recording" % len(shots))
        attach_frames(tl, shots)
        tl["logo_url"] = pathlib.Path(s["logo"]).as_uri() if s["logo"] else None
        tl["excel_screenshot_url"] = pathlib.Path(s["excel"]["screenshot"]).as_uri() if s["excel"]["screenshot"] else None
        (work / "timeline.json").write_text(json.dumps({k: v for k, v in tl.items() if k != "frames"}, indent=1),
                                            encoding="utf-8")
        if a.stills:
            beats = [(k, v) for k, v in tl["beats"].items() if v is not None and k != "end"]
            stills = [(k, min(tl["n"] - 1, int(round(v * tl["fps"])))) for k, v in beats]
            paths = render(tl, out_path, ffmpeg, stills)
        else:
            print("Drawing %d frames..." % tl["n"])
            paths = render(tl, out_path, ffmpeg)
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
        for pth in paths:
            print("Wrote", pth)
        return 0
    except tlm.RunVideoError as e:
        print("Cannot make the video: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
