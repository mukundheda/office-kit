"""Make the run video: a screen recording of a QA run plus its run log, in the agreed design.

Usage:
    python make_video.py <settings.json>              render the video
    python make_video.py <settings.json> --check      check the settings and run log, print the plan, render nothing
    python make_video.py <settings.json> --stills     render one picture per beat (ticket card, checks, closing...)
    python make_video.py <settings.json> --keep       keep the work folder (footage frames) after rendering

Needs: Python 3.9+, ffmpeg (on PATH, or "ffmpeg" in the settings), and Playwright for Python with Chromium:
    pip install playwright
    python -m playwright install chromium
"""
import argparse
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
    if not exe or not pathlib.Path(exe).exists() and not shutil.which(exe):
        raise tlm.RunVideoError("ffmpeg was not found. Install it (on Windows: winget install ffmpeg) and open a new "
                                "terminal, or put its full path in the settings as \"ffmpeg\".")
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


def extract_frames(ffmpeg, rec, rec_size, start, end, fps, folder):
    """Cut the part of the recording the video uses into still frames, one file per 1/fps second."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("s*.jpg"):
        old.unlink()
    width = min(rec_size[0], 2560)
    width -= width % 2
    cmd = [ffmpeg, "-v", "error", "-y", "-ss", "%.3f" % start, "-i", str(rec), "-t", "%.3f" % (end - start + 1.0 / fps),
           "-vf", "fps=%s,scale=%d:-2" % (fps, width), "-q:v", "2", str(folder / "s%06d.jpg")]
    subprocess.run(cmd, check=True)
    count = len(list(folder.glob("s*.jpg")))
    if not count:
        raise tlm.RunVideoError("no frames came out of the recording between %.1f s and %.1f s; check "
                                "recording_offset" % (start, end))
    return count


def attach_frames(tl, folder, start, fps, count):
    for f in tl["frames"]:
        idx = min(count - 1, max(0, int(round((f["src"] - start) * fps))))
        f["img"] = (folder / ("s%06d.jpg" % (idx + 1))).as_uri()


def plan_text(tl, settings, rec_size, rec_dur):
    lines = ["Ticket %s: %d stages, %d checks, run took %s" % (tl["ticket"], len(tl["stages"]), len(tl["checks"]),
                                                              tlm.fmt_long(tl["run_seconds"])),
             "Recording %dx%d, %s long; run starts %.1f s into it" % (rec_size[0], rec_size[1],
                                                                     tlm.fmt_long(rec_dur or 0), settings["recording_offset"]),
             "Video: %.1f s at %g fps (%d frames)" % (tl["duration"], tl["fps"], tl["n"])]
    for st in tl["stages"]:
        lines.append("  stage %-22s %6.1f s real, done at %5.1f s in the video" % (st["label"], st["seconds"], st["done_out"]))
    for c in tl["checks"]:
        lines.append("  check %-3s %-8s %-7s row fills at %5.1f s: %s" % (c["id"], c["kind"], c["result"], c["out"], c["title"]))
    lines.append("Closing line: " + " / ".join("%s %s" % (c["label"], c["value"]) for c in tl["texts"]["closing"]))
    return "\n".join(lines)


def render(tl, out_path, ffmpeg, stills=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise tlm.RunVideoError("Playwright is not installed. Run: pip install playwright, then "
                                "python -m playwright install chromium")
    page_url = (HERE / "overlay.html").as_uri()
    enc = None
    if stills is None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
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
                name = stills[k][0]
                path = out_path.parent / ("%s-%s.png" % (out_path.stem, name))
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
    ap = argparse.ArgumentParser(description="Make the run video from a recording and a run log.")
    ap.add_argument("settings")
    ap.add_argument("--check", action="store_true", help="check inputs and print the plan, render nothing")
    ap.add_argument("--stills", action="store_true", help="render one picture per beat instead of the video")
    ap.add_argument("--keep", action="store_true", help="keep the work folder of footage frames")
    a = ap.parse_args(argv)
    try:
        s = tlm.load_settings(a.settings)
        ffmpeg = find_ffmpeg(s)
        rec_size, rec_dur = probe(ffmpeg, s["recording"])
        rows = tlm.read_run_log(s["run_log"])
        tl = tlm.build(rows, s, rec_size)
        print(plan_text(tl, s, rec_size, rec_dur))
        srcs = [f["src"] for f in tl["frames"]]
        if rec_dur is not None and max(srcs) > rec_dur + 0.5:
            print("Note: the run log goes %.1f s past the end of the recording; the last frame is held."
                  % (max(srcs) - rec_dur))
        if min(srcs) < 0:
            print("Note: the run starts before the recording does; check recording_offset.")
        for key in ("logo",):
            if s[key] and not pathlib.Path(s[key]).exists():
                raise tlm.RunVideoError("%s file not found: %s" % (key, s[key]))
        if s["excel"]["screenshot"] and not pathlib.Path(s["excel"]["screenshot"]).exists():
            raise tlm.RunVideoError("excel.screenshot file not found: %s" % s["excel"]["screenshot"])
        if a.check:
            return 0
        out_path = pathlib.Path(s["output"])
        work = out_path.parent / (out_path.stem + "-work")
        start = max(0.0, min(srcs))
        end = max(start, min(max(srcs), rec_dur if rec_dur else max(srcs)))
        print("Cutting footage frames...")
        count = extract_frames(ffmpeg, s["recording"], rec_size, start, end, s["source_fps"], work)
        attach_frames(tl, work, start, s["source_fps"], count)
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
