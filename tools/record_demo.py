"""Record the 22 Dec demo video: real terminal sessions plus a tour of the live dashboard.

1. Runs each terminal command for real under `script`, which logs the output with timing.
2. Replays those logs in a terminal-style page in headless Chromium (waits over 1.5 s are shortened)
   and tours a fresh build of the dashboard pages, while Playwright records the screen. The fresh build
   equals the live site apart from the footer (tools/verify_numbers.py --live checks that).
3. Converts the recording to H.264 MP4 with ffmpeg.

Usage: uv run --with playwright==1.64.0 python tools/record_demo.py OUT.mp4
Needs: uv, ffmpeg and `playwright install chromium-headless-shell ffmpeg` (same Playwright version; the system
Chromium stalls Playwright's screen recording). The CLI is installed into a temporary uv tool dir,
so nothing is added to the user's PATH.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

WS = Path(__file__).resolve().parents[1]
REPO = "https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems"
DASH = "https://pfreimd-dashboard.vercel.app"
W, H = 1280, 720
MAX_WAIT = 1.5  # seconds; longer pauses in the recorded output are shortened in the replay

out = Path(sys.argv[1]).resolve()
tmp = Path(tempfile.mkdtemp(prefix="pfreimd-video-"))
env = {**os.environ, "NO_COLOR": "1", "UV_NO_PROGRESS": "1", "TERM": "dumb", "COLUMNS": "118",
       "UV_TOOL_DIR": str(tmp / "uv-tools"), "UV_TOOL_BIN_DIR": str(tmp / "bin"),
       "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"}


def record(name: str, cmd: str, cwd: Path) -> dict:
    """Run cmd under script(1); return {cmd, chunks: [[delay_s, text], ...]}."""
    log, timing = tmp / f"{name}.out", tmp / f"{name}.timing"
    subprocess.run(["script", "-q", "-E", "never", "--log-out", str(log), "--log-timing", str(timing), "-c", cmd],
                   cwd=cwd, env=env, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    data = log.read_bytes()
    # script writes a header and a footer line into --log-out; the timing file covers the bytes in between
    start = data.index(b"\n") + 1
    chunks, pos = [], start
    for line in timing.read_text().splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "O":
            delay, n = float(parts[1]), int(parts[2])
        elif len(parts) == 2:
            delay, n = float(parts[0]), int(parts[1])
        else:
            continue
        text = data[pos:pos + n].decode("utf-8", "replace")
        pos += n
        chunks.append([min(delay, MAX_WAIT), re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r\n", "\n")])
    return {"cmd": cmd, "chunks": chunks}


TERM_PAGE = """<!doctype html><meta charset=utf-8><style>
body{margin:0;background:#0f1b2d;color:#e6edf3;font:15px/1.38 "Noto Sans Mono","DejaVu Sans Mono",monospace}
#t{white-space:pre-wrap;padding:22px 28px 70px;height:%(h)dpx;box-sizing:border-box;overflow:hidden}
.p{color:#38c3c9}.cap{position:fixed;left:0;right:0;bottom:0;background:#007D83;color:#fff;
font:600 17px "Noto Sans",sans-serif;padding:12px 28px}.note{float:right;font-weight:400;opacity:.85;font-size:13px}
</style><div id=t></div><div class=cap>%(caption)s<span class=note>real output, replayed; pauses over %(wait)s s shortened</span></div>
<script>
const S=%(sessions)s, t=document.getElementById('t'), sleep=ms=>new Promise(r=>setTimeout(r,ms));
function put(s){ for(const ch of s){ if(ch==='\\r'){ const i=t.textContent.lastIndexOf('\\n'); t.textContent=t.textContent.slice(0,i+1);} else t.append(ch);} t.scrollTop=t.scrollHeight; }
(async()=>{ for(const s of S){ const p=document.createElement('span'); p.className='p'; p.textContent='$ '; t.append(p);
  for(const ch of s.cmd){ t.append(ch); await sleep(28);} t.append('\\n'); await sleep(400);
  for(const [d,txt] of s.chunks){ await sleep(d*1000); put(txt);} await sleep(1800);}
  document.title='done'; })();
</script>"""

CARD = """<!doctype html><meta charset=utf-8><style>body{margin:0;height:%(h)dpx;display:flex;flex-direction:column;
justify-content:center;padding:0 90px;font-family:"Noto Sans",sans-serif;color:#182B4B;background:#fff}
.bar{border-left:10px solid #007D83;padding-left:26px}h1{font-size:40px;margin:0 0 10px}p{font-size:22px;margin:6px 0;color:#5E6B7E}
.t{color:#007D83;font-weight:700}</style><div class=bar>%(body)s</div>"""


def card_page(name: str, body: str) -> Path:
    p = tmp / f"{name}.html"
    p.write_text(CARD % {"h": H, "body": body})
    return p


def term_page(name: str, caption: str, sessions: list[dict]) -> Path:
    p = tmp / f"{name}.html"
    p.write_text(TERM_PAGE % {"h": H, "caption": html.escape(caption), "wait": MAX_WAIT,
                              "sessions": json.dumps(sessions)})
    return p


def caption(page, text: str) -> None:
    """Chapter caption drawn over the dashboard (a video annotation; the page content is unchanged)."""
    page.evaluate("""t => { let c = document.getElementById('vcap'); if (!c) { c = document.createElement('div');
      c.id = 'vcap'; c.style.cssText = 'position:fixed;left:0;right:0;bottom:0;background:#007D83;color:#fff;' +
      'font:600 17px Noto Sans,sans-serif;padding:12px 28px;z-index:9'; document.body.append(c); } c.textContent = t; }""",
                  text)


def scroll_to(page, selector: str, pause: float, offset: int = 10) -> None:
    page.evaluate("""([s, o]) => { const e = document.querySelector(s);
      window.scrollTo({top: e.getBoundingClientRect().top + window.scrollY - o, behavior: 'smooth'}); }""",
                  [selector, offset])
    page.wait_for_timeout(int(pause * 1000))


# ---- 1 real terminal sessions --------------------------------------------------------------------
sim = WS / "simulation"
install = record("install", f'uv tool install "git+{REPO}#subdirectory=simulation"', tmp)
helps = record("help", "moulding-sim --help", tmp)
tests = record("tests", "uv run pytest -q", sim)
demo = record("demo", "moulding-sim demo --trace 1", tmp)
site = tmp / "site"
subprocess.run(["uv", "run", "moulding-sim", "dashboard", "--site", str(site)], cwd=sim, check=True,
               capture_output=True)
commit = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=WS, capture_output=True, text=True,
                        check=True).stdout.strip()

# ---- 2 screen recording ------------------------------------------------------------------------------
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": W, "height": H}, record_video_dir=str(tmp / "rec"),
                              record_video_size={"width": W, "height": H}, device_scale_factor=1)
    page = ctx.new_page()

    page.goto(card_page("title", "<h1>Gerresheimer Pfreimd: AI scheduling and maintenance</h1>"
                        "<p>Demo video · MDM2 Case Study, Group 7 · 22 Dec 2026</p>"
                        "<p class=t>1 Install · 2 Tests · 3 Live demo · 4 Dashboard</p>").as_uri())
    page.wait_for_timeout(4500)

    for name, cap, sessions in (("t1", "1  Install the command-line tool from GitHub (clean folder)", [install, helps]),
                                ("t2", "2  Run the test suite from a clone", [tests]),
                                ("t3", "3  Live demo: one 12-week scenario, five policies, one traced decision", [demo])):
        page.goto(term_page(name, cap, sessions).as_uri())
        page.wait_for_function("document.title === 'done'", timeout=180_000)

    page.goto((site / "index.html").as_uri(), wait_until="load")
    caption(page, f"4  Dashboard, same pages as pfreimd-dashboard.vercel.app (commit {commit}): base scenario")
    page.wait_for_timeout(4000)
    scroll_to(page, "table.kpi", 4500, 60)
    caption(page, "Press states under PRED-MO: moulding, setups, breakdowns (red), preventive maintenance (purple)")
    scroll_to(page, "svg[aria-label='Press states']", 5000, 90)
    caption(page, "The weights PRED-MO actually ran with, tuned by NSGA-II")
    scroll_to(page, "section.mid", 6500)
    caption(page, "Evidence: means over the 100 held-out seeds and paired t-tests against the tuned wear rule")
    scroll_to(page, "section.mid table.kpi", 6500, 120)
    caption(page, "Decision trace: why PRED-MO picked each order")
    scroll_to(page, "section.bottom", 3000)
    page.locator("section.bottom details.tr").nth(1).locator("summary").click()
    page.wait_for_timeout(4500)
    page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
    page.wait_for_timeout(1500)
    for sc in ("high", "harsh"):
        page.locator("nav.sw a", has_text=sc).click()
        page.wait_for_load_state("load")
        caption(page, f"Scenario switcher: {sc} demand" if sc == "high" else "Scenario switcher: harsh wear (never used for tuning)")
        page.wait_for_timeout(3500)
        scroll_to(page, "section.mid table.kpi", 5000, 120)

    page.goto(card_page("end", f"<h1>Run it yourself</h1><p class=t>{DASH}</p><p>{REPO}</p>"
                        "<p>simulation/RUN.md · release v1.0.0 (wheel + this video)</p>").as_uri())
    page.wait_for_timeout(5000)
    video = Path(page.video.path())
    ctx.close()
    browser.close()

# ---- 3 encode ------------------------------------------------------------------------------------
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-c:v", "libx264", "-preset", "slow", "-crf", "26",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", str(out)], check=True)
shutil.rmtree(tmp, ignore_errors=True)
print("wrote", out)
