"""Make a made-up run to try the video on: a fake screen recording, its run log and a settings file.

Usage:
    python make_sample.py <folder>
    python make_video.py <folder>/sample-settings.json

The "recording" is a drawn page (a terminal on the left, a sales dashboard on the right), so it shows
nothing real. Use it to see what the video looks like before you have a recording of your own.
"""
import datetime
import json
import pathlib
import shutil
import subprocess
import sys

OFFSET = 2.0          # the recording starts 2 s before the run's start line
FPS = 10
TERM = [24, 24, 836, 1032]
DASH = [884, 24, 1012, 1032]
TILES = {"sales": [910, 132, 300, 170], "orders": [1230, 132, 300, 170], "regions": [1550, 132, 320, 170]}
CHART = [910, 330, 960, 400]

STAGES = [("Ticket in", 0.5, 6.0), ("Read with SOP", 6.5, 14.0), ("Agree tests", 14.5, 24.5),
          ("Run checks", 25.0, 52.5), ("Write report", 53.0, 60.0), ("Show result", 60.5, 64.0)]
APPROVED = 23.5
END = 64.5
CHECKS = [  # finish time, id, kind, title, expected, where the cursor goes
    (31.0, "1", "screen", "Total sales tile matches the source", "$1.24M", "sales"),
    (36.0, "2", "screen", "Orders count for the year", "8,412", "orders"),
    (41.5, "3", "database", "Region totals match the database", "6 regions", None),
    (46.5, "4", "screen", "North region bar shows its total", "$312k", "chart"),
    (51.5, "5", "database", "No order is counted twice", "0 repeats", None),
]
LINES = [  # run time, text, colour
    (0.6, "$ qa-run ITEM-101", "#9AD"), (1.5, "Reading ticket ITEM-101: Sales dashboard shows the right totals", "#DDD"),
    (3.0, "  5 things to check, test login, read only", "#AAA"),
    (6.6, "Reading the QA SOP for dashboard tickets", "#DDD"), (9.0, "  kinds: number match, coverage, spot check", "#AAA"),
    (11.5, "  a check that cannot run is a fail, never a skip", "#AAA"),
    (14.6, "Test plan: 5 checks (3 on screen, 2 in the database)", "#DDD"),
    (16.0, "  1 Total sales tile    2 Orders count    3 Region totals", "#AAA"),
    (17.0, "  4 North region bar    5 No double counting", "#AAA"),
    (18.5, "Approve this plan? (y/n)", "#E8C468"), (23.5, "  y  approved", "#7C7"),
    (25.1, "Running checks", "#DDD"),
    (31.0, "check 1 PASS  Total sales: expected $1.24M, seen $1.24M", "#7C7"),
    (36.0, "check 2 PASS  Orders: expected 8,412, seen 8,412", "#7C7"),
    (37.5, "database (read only): SELECT region, SUM(amount) FROM sales", "#8BD"),
    (39.0, "  6 rows: North 312k, South 284k, East 201k, ...", "#AAA"),
    (41.5, "check 3 PASS  Region totals = database (6 of 6)", "#7CF"),
    (46.5, "check 4 FAIL  North bar: expected $312k, seen $298k", "#E77"),
    (48.0, "database (read only): SELECT order_id, COUNT(*) ... HAVING > 1", "#8BD"),
    (49.5, "  0 rows", "#AAA"),
    (51.5, "check 5 PASS  No order counted twice", "#7CF"),
    (53.1, "Writing report: 5 of 5 passed", "#DDD"), (56.0, "  test report.xlsx saved", "#AAA"),
    (60.6, "Opening the report", "#DDD"), (64.2, "Done in 1 min 4 s", "#7C7"),
]

PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box;margin:0;padding:0} body{width:1920px;height:1080px;background:#2B2F36;font-family:"Segoe UI","Avenir Next",sans-serif;overflow:hidden}
#term{position:absolute;left:24px;top:24px;width:836px;height:1032px;background:#111417;border-radius:10px;padding:14px 18px;font:19px/30px Menlo,Consolas,monospace;color:#DDD;overflow:hidden}
#term .tb{color:#777;font:600 15px/22px "Segoe UI",sans-serif;margin-bottom:12px}
#term div.l{white-space:pre;overflow:hidden;text-overflow:ellipsis}
#dash{position:absolute;left:884px;top:24px;width:1012px;height:1032px;background:#F5F6F8;border-radius:10px;color:#222}
#dash h1{position:absolute;left:26px;top:30px;font-size:34px;font-weight:650}
#dash .sub{position:absolute;left:28px;top:80px;color:#777;font-size:18px}
.tile{position:absolute;background:#fff;border-radius:12px;box-shadow:0 2px 8px rgba(0,0,0,.08);padding:22px 24px}
.tile .k{color:#666;font-size:20px} .tile .v{font-size:52px;font-weight:650;margin-top:14px}
#chart{position:absolute;background:#fff;border-radius:12px;box-shadow:0 2px 8px rgba(0,0,0,.08)}
#chart .k{position:absolute;left:24px;top:18px;color:#666;font-size:20px}
.bar{position:absolute;bottom:50px;width:110px;background:#5B8DEF;border-radius:6px 6px 0 0}
.bl{position:absolute;bottom:16px;width:110px;text-align:center;color:#555;font-size:18px}
#table{position:absolute;left:26px;top:756px;width:960px;background:#fff;border-radius:12px;box-shadow:0 2px 8px rgba(0,0,0,.08);padding:14px 24px;font-size:20px}
#table div{display:flex;justify-content:space-between;padding:9px 0;border-bottom:1px solid #EEE}
#cur{position:absolute;width:22px;height:22px;border-radius:50%;background:rgba(230,80,60,.85);box-shadow:0 0 0 6px rgba(230,80,60,.25)}
</style></head><body>
<div id="term"><div class="tb">Terminal</div><div id="lines"></div></div>
<div id="dash"><h1>Sales dashboard</h1><div class="sub">This year, all regions</div></div>
<div id="cur"></div>
<script>
const D=document.getElementById('dash');
function tile(id,x,y,w,h,k,v){const t=document.createElement('div');t.className='tile';t.style.cssText=`left:${x-884}px;top:${y-24}px;width:${w}px;height:${h}px`;t.innerHTML=`<div class="k">${k}</div><div class="v">${v}</div>`;D.appendChild(t);}
tile('s',910,132,300,170,'Total sales','$1.24M');tile('o',1230,132,300,170,'Orders','8,412');tile('r',1550,132,320,170,'Regions','6');
const c=document.createElement('div');c.id='chart';c.style.cssText='left:26px;top:306px;width:960px;height:400px';c.innerHTML='<div class="k">Sales by region</div>';D.appendChild(c);
[['North',312],['South',284],['East',201],['West',188],['Central',151],['Coast',104]].forEach(([n,v],i)=>{const b=document.createElement('div');b.className='bar';b.style.cssText=`left:${50+i*150}px;height:${v}px`;c.appendChild(b);const l=document.createElement('div');l.className='bl';l.style.left=(50+i*150)+'px';l.textContent=n;c.appendChild(l);});
const tb=document.createElement('div');tb.id='table';tb.innerHTML=[['Top products','Sales'],['Desk chair','$182k'],['Standing desk','$164k'],['Monitor arm','$97k'],['Lamp','$61k']].map(r=>`<div><span>${r[0]}</span><span>${r[1]}</span></div>`).join('');D.appendChild(tb);
window.at=function(lines,cx,cy,show){document.getElementById('lines').innerHTML=lines.map(l=>`<div class="l" style="color:${l[1]}">${l[0].replace(/&/g,'&amp;').replace(/</g,'&lt;')}</div>`).join('');
 const k=document.getElementById('cur');k.style.left=(cx-11)+'px';k.style.top=(cy-11)+'px';k.style.opacity=show?1:0;};
</script></body></html>"""


def line_y(index):
    return 24 + 14 + 22 + 12 + index * 30


def cursor_at(run_t):
    """Where the fake mouse is: it glides to the thing each screen check reads."""
    spots = {"sales": TILES["sales"], "orders": TILES["orders"], "chart": CHART}
    prev_t, prev = 25.0, (1400.0, 900.0)
    for t, _, kind, _, _, where in CHECKS:
        if where is None:
            continue
        r = spots[where]
        goal = (r[0] + r[2] * 0.5, r[1] + r[3] * 0.55)
        start = t - 4.0
        if run_t < start:
            return prev, prev_t <= run_t
        if run_t < start + 1.5:
            u = (run_t - start) / 1.5
            u = u * u * (3 - 2 * u)
            return (prev[0] + (goal[0] - prev[0]) * u, prev[1] + (goal[1] - prev[1]) * u), True
        prev_t, prev = t, goal
        if run_t < t + 1:
            return goal, True
    return prev, 25.0 <= run_t < 52.5


def run_log_lines(fail_ids=("4",), scale=1.0, hour=9):
    """The run log as qa-run would write it. The first run fails check 4; the rerun (after a fix) passes
    everything and goes a little faster."""
    t0 = datetime.datetime(2026, 1, 5, hour, 0, 0)
    ev = [(0.0, {"event": "start", "ticket": "ITEM-101", "title": "Sales dashboard shows the right totals"})]
    for name, a, b in STAGES:
        ev.append((a, {"event": "stage-start", "stage": name}))
        ev.append((b, {"event": "stage-end", "stage": name}))
    ev.append((APPROVED, {"event": "approved"}))
    for t, cid, kind, title, expected, _ in CHECKS:
        ev.append((t, {"event": "check", "id": cid, "title": title, "kind": kind,
                       "result": "fail" if cid in fail_ids else "pass", "note": expected}))
    ev.append((END, {"event": "end"}))
    ev.sort(key=lambda e: e[0])
    out, last = [], 0.0
    for t, row in ev:
        t = round(t * scale, 2)
        if row["event"] == "check":
            row["seconds"] = round(t - last, 2)
        if row["event"] in ("check", "stage-start", "approved", "start"):
            last = t
        full = {"event": row["event"], "t": t, "at": (t0 + datetime.timedelta(seconds=t)).isoformat(timespec="seconds")}
        full.update({k: v for k, v in row.items() if k != "event"})
        out.append(json.dumps(full))
    return out


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) != 1:
        print(__doc__)
        return 1
    folder = pathlib.Path(argv[0]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("ffmpeg was not found on PATH")
        return 1
    from playwright.sync_api import sync_playwright

    (folder / "sample-run.jsonl").write_text("\n".join(run_log_lines()) + "\n", encoding="utf-8")
    (folder / "sample-rerun.jsonl").write_text("\n".join(run_log_lines((), 0.8, 10)) + "\n", encoding="utf-8")
    db_lines = [i for i, l in enumerate(LINES) if l[1].startswith("database")]
    settings = json.loads((pathlib.Path(__file__).resolve().parent.parent / "settings.example.json").read_text(encoding="utf-8"))
    settings.update({
        "recording": "sample-recording.mp4", "run_log": "sample-run.jsonl", "output": "sample-video.mp4",
        "recording_offset": OFFSET, "logo": None,
        "regions": {"run": TERM, "dashboard": DASH},
    })
    settings["rerun"]["log"] = "sample-rerun.jsonl"
    settings["checks"] = {
        "1": {"expected": "$1.24M", "spot": TILES["sales"]},
        "2": {"expected": "8,412", "spot": TILES["orders"]},
        "3": {"expected": "6 regions", "spot": [24, line_y(db_lines[0]) - 8, 836, 3 * 30 + 16]},
        "4": {"expected": "$312k", "spot": CHART},
        "5": {"expected": "0 repeats", "spot": [24, line_y(db_lines[1]) - 8, 836, 3 * 30 + 16]},
    }
    (folder / "sample-settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")

    page_file = folder / "sample-screen.html"
    page_file.write_text(PAGE, encoding="utf-8")
    total = OFFSET + END + 1.0
    enc = subprocess.Popen([ffmpeg, "-v", "error", "-y", "-f", "image2pipe", "-c:v", "png", "-framerate", str(FPS), "-i", "-",
                            "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", str(folder / "sample-recording.mp4")],
                           stdin=subprocess.PIPE)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(page_file.as_uri())
        for i in range(int(total * FPS)):
            run_t = i / FPS - OFFSET
            shown = [[txt, col] for t, txt, col in LINES if t <= run_t]
            (cx, cy), show = cursor_at(run_t)
            page.evaluate("a => window.at(a[0], a[1], a[2], a[3])", [shown, cx, cy, show])
            enc.stdin.write(page.screenshot(type="png"))
        b.close()
    enc.stdin.close()
    enc.wait()
    page_file.unlink(missing_ok=True)
    print("Sample written to", folder)
    print("Next: python make_video.py", folder / "sample-settings.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
