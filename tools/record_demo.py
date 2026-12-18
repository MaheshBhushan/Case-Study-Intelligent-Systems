"""Record the 22 Dec demo video: real terminal sessions plus a tour of the dashboard pages.

1. Runs each terminal command for real under `script`, which logs the output with timing, and builds the
   dashboard pages from the current code (they equal the live site apart from the footer;
   tools/verify_numbers.py --live checks that).
2. Steps through the replay frame by frame in headless Chromium: every terminal state and every scroll
   position is one screenshot with its own duration. Pauses longer than 1.5 s in the output are shortened.
3. Joins the frames into an H.264 MP4 with ffmpeg.

Usage: uv run --with playwright==1.64.0 python tools/record_demo.py OUT.mp4
Needs: uv, ffmpeg and `playwright install chromium-headless-shell` for the same Playwright version.
The CLI is installed into a temporary uv tool dir, so nothing is added to the user's PATH.
"""
import html
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

WS = Path(__file__).resolve().parents[1]
SIM = WS / "simulation"
REPO = "https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems"
DASH = "https://pfreimd-dashboard.vercel.app"
W, H = 1280, 720
MAX_WAIT = 1.5  # seconds; longer pauses in the recorded output are shortened in the replay
FPS = 25

out = Path(sys.argv[1]).resolve()
tmp = Path(tempfile.mkdtemp(prefix="pfreimd-video-"))
env = {**{k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"},
       "NO_COLOR": "1", "UV_NO_PROGRESS": "1", "TERM": "dumb", "COLUMNS": "118",
       "UV_TOOL_DIR": str(tmp / "uv-tools"), "UV_TOOL_BIN_DIR": str(tmp / "bin"),
       "PATH": f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"}


def record(cmd: str, cwd: Path) -> tuple[str, list[tuple[float, str]]]:
    """Run cmd under script(1); return (cmd, [(delay_s, text), ...]) as it appeared on the terminal."""
    log, timing = tmp / "s.out", tmp / "s.timing"
    subprocess.run(["script", "-q", "-E", "never", "--log-out", str(log), "--log-timing", str(timing), "-c", cmd],
                   cwd=cwd, env=env, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    data = log.read_bytes()
    pos = data.index(b"\n") + 1  # skip the "Script started" header line
    chunks = []
    for line in timing.read_text().splitlines():
        parts = line.split()
        delay, n = (float(parts[1]), int(parts[2])) if parts[0] == "O" else (float(parts[0]), int(parts[1]))
        text = data[pos:pos + n].decode("utf-8", "replace")
        pos += n
        chunks.append((delay, re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).replace("\r\n", "\n")))
    return cmd, chunks


STYLE = """body{margin:0;width:%dpx;height:%dpx;overflow:hidden;font-family:"Noto Sans",sans-serif}
.cap{position:fixed;left:0;right:0;bottom:0;background:#007D83;color:#fff;font:600 17px "Noto Sans",sans-serif;
padding:12px 28px;z-index:9}.note{float:right;font-weight:400;opacity:.85;font-size:13px}""" % (W, H)
TERM = f"""<!doctype html><meta charset=utf-8><style>{STYLE}
body{{background:#0f1b2d}}#t{{white-space:pre-wrap;color:#e6edf3;font:15px/1.38 "Noto Sans Mono","DejaVu Sans Mono",
monospace;padding:22px 28px;height:{H - 50}px;box-sizing:border-box;overflow:hidden;display:flex;flex-direction:column;
justify-content:flex-end}}</style><div id=t></div><div class=cap id=c></div>"""
CARD = f"""<!doctype html><meta charset=utf-8><style>{STYLE}
body{{display:flex;flex-direction:column;justify-content:center;padding:0 90px;box-sizing:border-box;color:#182B4B}}
.bar{{border-left:10px solid #007D83;padding-left:26px}}h1{{font-size:40px;margin:0 0 10px}}
p{{font-size:22px;margin:6px 0;color:#5E6B7E}}.t{{color:#007D83;font-weight:700}}</style><div class=bar>%s</div>"""
CAPTION_JS = """t => { let c = document.getElementById('vcap'); if (!c) { c = document.createElement('div');
  c.id = 'vcap'; c.className = 'cap'; c.style.cssText = 'position:fixed;left:0;right:0;bottom:0;background:#007D83;' +
  'color:#fff;font:600 17px Noto Sans,sans-serif;padding:12px 28px;z-index:9'; document.body.append(c); }
  c.textContent = t; }"""


class Film:
    """Screenshots with durations, joined by ffmpeg's concat demuxer."""

    def __init__(self, page):
        self.page, self.frames = page, []

    def snap(self, seconds: float) -> None:
        p = tmp / "frames" / f"{len(self.frames):05d}.png"
        self.page.screenshot(path=str(p))
        self.frames.append((p, max(seconds, 1 / FPS)))

    def scroll(self, y: float, seconds: float = 0.8) -> None:
        y0 = self.page.evaluate("window.scrollY")
        y = min(y, self.page.evaluate("document.documentElement.scrollHeight - innerHeight"))
        n = max(1, int(seconds * FPS))
        for i in range(1, n + 1):
            e = 0.5 - 0.5 * math.cos(math.pi * i / n)  # ease in-out
            self.page.evaluate(f"window.scrollTo(0, {y0 + (y - y0) * e})")
            self.snap(1 / FPS)

    def scroll_to(self, selector: str, hold: float, offset: int = 10) -> None:
        y = self.page.evaluate(f"document.querySelector({selector!r}).getBoundingClientRect().top + scrollY - {offset}")
        self.scroll(y)
        self.snap(hold)

    def write(self, path: Path) -> None:
        lst = tmp / "frames.txt"
        lines = [f"file '{p}'\nduration {d:.3f}" for p, d in self.frames] + [f"file '{self.frames[-1][0]}'"]
        lst.write_text("\n".join(lines) + "\n")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
                        "-movflags", "+faststart", str(path)], check=True)


def terminal(film: Film, caption: str, sessions) -> None:
    page = film.page
    page.set_content(TERM)
    page.evaluate("t => document.getElementById('c').innerHTML = t",
                  f"{html.escape(caption)}<span class=note>real output, replayed; pauses over {MAX_WAIT} s shortened</span>")
    shown = ""

    def show(text, seconds):
        page.evaluate("t => document.getElementById('t').textContent = t", text)
        film.snap(seconds)

    for cmd, chunks in sessions:
        for i in range(0, len(cmd) + 1, 4):
            show(shown + "$ " + cmd[:i], 0.05)
        shown += f"$ {cmd}\n"
        pending, wait = "", 0.4
        for delay, text in chunks:
            if pending and min(delay, MAX_WAIT) >= 0.12:  # show what has arrived before a visible pause
                show(shown, wait)
                wait = 0.0
            wait += min(delay, MAX_WAIT)
            for ch in text:
                if ch == "\r":
                    shown = shown[:shown.rfind("\n") + 1]
                else:
                    shown += ch
            pending = text
        show(shown, max(wait, 0.1) + 2.0)


# ---- 1 real terminal sessions and a fresh dashboard build -----------------------------------------
install = record(f'uv tool install "git+{REPO}#subdirectory=simulation"', tmp)
helps = record("moulding-sim --help", tmp)
tests = record("uv run pytest -q", SIM)
demo = record("moulding-sim demo --trace 1", tmp)
site = tmp / "site"
subprocess.run(["uv", "run", "moulding-sim", "dashboard", "--site", str(site)], cwd=SIM, check=True,
               capture_output=True)
commit = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=WS, capture_output=True, text=True,
                        check=True).stdout.strip()
(tmp / "frames").mkdir()

# ---- 2 frames --------------------------------------------------------------------------------------
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": W, "height": H})
    film = Film(page)

    page.set_content(CARD % ("<h1>Gerresheimer Pfreimd: AI scheduling and maintenance</h1>"
                             "<p>Demo video · MDM2 Case Study, Group 7 · 22 Dec 2026</p>"
                             "<p class=t>1 Install · 2 Tests · 3 Live demo · 4 Dashboard</p>"))
    film.snap(4.5)
    terminal(film, "1  Install the command-line tool from GitHub (clean folder)", [install, helps])
    terminal(film, "2  Run the test suite from a clone", [tests])
    terminal(film, "3  Live demo: one 12-week scenario, five policies, one traced decision", [demo])

    page.goto((site / "index.html").as_uri(), wait_until="load")
    page.evaluate(CAPTION_JS, f"4  Dashboard, same pages as pfreimd-dashboard.vercel.app (commit {commit}): base scenario")
    film.snap(4.0)
    film.scroll_to("table.kpi", 4.5, 60)
    page.evaluate(CAPTION_JS, "Press states under PRED-MO: moulding, setups, breakdowns (red), preventive maintenance (purple)")
    film.scroll_to("svg[aria-label='Press states']", 5.0, 90)
    page.evaluate(CAPTION_JS, "The weights PRED-MO actually ran with, tuned by NSGA-II")
    film.scroll_to("section.mid", 6.5)
    page.evaluate(CAPTION_JS, "Evidence: means over the 100 held-out seeds and paired t-tests against the tuned wear rule")
    film.scroll_to("section.mid table.kpi", 6.5, 120)
    page.evaluate(CAPTION_JS, "Decision trace: why PRED-MO picked each order")
    film.scroll_to("section.bottom", 2.5)
    page.locator("section.bottom details.tr").nth(1).locator("summary").click()
    film.snap(4.5)
    film.scroll(0)
    for sc, cap in (("high", "Scenario switcher: high demand"), ("harsh", "Scenario switcher: harsh wear, never used for tuning")):
        page.locator("nav.sw a", has_text=sc).click()
        page.wait_for_load_state("load")
        page.evaluate(CAPTION_JS, cap)
        film.snap(3.5)
        film.scroll_to("section.mid table.kpi", 5.0, 120)
        film.scroll(0, 0.4)

    page.set_content(CARD % (f"<h1>Run it yourself</h1><p class=t>{DASH}</p><p>{REPO}</p>"
                             "<p>simulation/RUN.md · release v1.0.0 (wheel + this video)</p>"))
    film.snap(5.0)
    browser.close()

# ---- 3 encode ------------------------------------------------------------------------------------
film.write(out)
shutil.rmtree(tmp, ignore_errors=True)
print("wrote", out, f"({len(film.frames)} frames, {sum(d for _, d in film.frames):.0f} s)")
