"""Build the 22 Dec deck (demo video, run instructions, packaging status, final results) in the house style.

Usage (from simulation/, so the package and its results are importable):
  uv run --with python-pptx --with matplotlib python ../tools/build_22dec_deck.py OUT.pptx SITE_DIR VIDEO.mp4
SITE_DIR holds the dashboard pages from `moulding-sim dashboard --site SITE_DIR`. Every number on the slides
comes from tools/claims.py; tools/verify_numbers.py checks the saved deck against it.
"""
import io
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Pt

sys.path.insert(0, str(Path(__file__).resolve().parent))
from claims import MINUS, SCENARIOS, claims, pair

C = claims()
WS = Path(__file__).resolve().parents[1]
OLD = Presentation(WS / "Progress_Presentation_Gerresheimer_Pfreimd.pptx")
LOGO = next(sh.image.blob for sh in OLD.slides[1].shapes if sh.shape_type == 13)
REPO = "https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems"
DASH_URL = "https://pfreimd-dashboard.vercel.app"
RELEASE = f"{REPO}/releases/tag/v1.0.0"

TEAL, NAVY, MUTED, LINE, CARD, WHITE = (RGBColor(0, 125, 131), RGBColor(24, 43, 75), RGBColor(94, 107, 126),
                                         RGBColor(0xDE, 0xE6, 0xEE), RGBColor(0xEF, 0xF5, 0xF8), RGBColor(255, 255, 255))
HEX = {"teal": "#007D83", "navy": "#182B4B", "muted": "#5E6B7E", "line": "#DEE6EE", "amber": "#E0A100"}
IN = 914400
DATE = "22 DEC 2026  |  DEMO VIDEO, RUN INSTRUCTIONS & PACKAGING"

out, site, video = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
prs = Presentation()
prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
BLANK = prs.slide_layouts[6]
n_slide = 0


def emu(v):
    return Emu(int(v * IN))


def box(s, x, y, w, h, color):
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, emu(x), emu(y), emu(w), emu(h))
    r.fill.solid(); r.fill.fore_color.rgb = color; r.line.fill.background(); r.shadow.inherit = False
    return r


def text(s, x, y, w, h, lines, size=14, color=NAVY, bold=False, font="Aptos"):
    tb = s.shapes.add_textbox(emu(x), emu(y), emu(w), emu(h))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, ln in enumerate([lines] if isinstance(lines, str) else lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        ln, kw = ln if isinstance(ln, tuple) else (ln, {})
        r = p.add_run(); r.text = ln
        r.font.name = kw.get("font", font); r.font.size = Pt(kw.get("size", size))
        r.font.bold = kw.get("bold", bold); r.font.color.rgb = kw.get("color", color)
        p.space_after = Pt(kw.get("after", 4))
    return tb


def link(s, x, y, w, label, url, size=12):
    tb = text(s, x, y, w, 0.35, label, size, TEAL, True)
    tb.text_frame.paragraphs[0].runs[0].hyperlink.address = url
    return tb


def slide(title):
    global n_slide
    n_slide += 1
    s = prs.slides.add_slide(BLANK)
    box(s, 0.62, 0.42, 0.09, 0.62, TEAL)
    text(s, 0.85, 0.42, 9.9, 0.75, title, 28, NAVY, True)
    box(s, 0.62, 1.15, 12.0, 0.025, LINE)
    s.shapes.add_picture(io.BytesIO(LOGO), Emu(9966960), Emu(274320), height=Emu(415777))
    text(s, 0.67, 7.07, 4.6, 0.25, DATE, 9, MUTED)
    text(s, 5.4, 7.07, 6, 0.25, "MDM2  •  Intelligent Systems in Production  •  Group 7", 9, MUTED)
    text(s, 12.2, 7.03, 0.5, 0.25, f"{n_slide:02d}", 10, MUTED)
    return s


def card(s, x, y, w, h, head, body, dark=False, hsize=14, bsize=12):
    box(s, x, y, w, h, TEAL if dark else CARD)
    text(s, x + 0.12, y + 0.1, w - 0.24, 0.35, head, hsize, WHITE if dark else TEAL, True)
    text(s, x + 0.12, y + 0.48, w - 0.24, h - 0.55, body, bsize, WHITE if dark else NAVY)


def code(s, x, y, w, h, lines, size=12):
    box(s, x, y, w, h, NAVY)
    text(s, x + 0.15, y + 0.12, w - 0.3, h - 0.2, lines, size, WHITE, font="Consolas")


def table(s, x, y, w, rows, widths, size=11, rh=0.32, bold_rows=()):
    t = s.shapes.add_table(len(rows), len(rows[0]), emu(x), emu(y), emu(w), emu(rh * len(rows))).table
    for j, cw in enumerate(widths):
        t.columns[j].width = emu(cw)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.cell(i, j); c.text = str(v)
            c.fill.solid(); c.fill.fore_color.rgb = TEAL if i == 0 else (CARD if i % 2 else WHITE)
            c.margin_top = c.margin_bottom = Emu(30000)
            for p in c.text_frame.paragraphs:
                for r in p.runs:
                    r.font.name = "Aptos"; r.font.size = Pt(size); r.font.bold = i == 0 or i in bold_rows
                    r.font.color.rgb = WHITE if i == 0 else NAVY
    return t


def picture(s, fig, x, y, w):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", transparent=True)
    plt.close(fig)
    buf.seek(0)
    s.shapes.add_picture(buf, emu(x), emu(y), width=emu(w))


def shot(page: str, view: str, height: int) -> io.BytesIO:
    """Screenshot one part of a dashboard page with headless Chromium."""
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "shot.png"
        subprocess.run(["chromium", "--headless", "--disable-gpu", "--hide-scrollbars", f"--window-size=1300,{height}",
                        f"--screenshot={png}", f"{(site / page).resolve().as_uri()}#{view}"], check=True,
                       capture_output=True)
        return io.BytesIO(png.read_bytes())


def poster() -> io.BytesIO:
    """First frame after the title card, as the video's poster image."""
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "poster.png"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(video), "-frames:v", "1", str(png)],
                       check=True)
        return io.BytesIO(png.read_bytes())


def duration() -> str:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, check=True)
    sec = round(float(r.stdout))
    return f"{sec // 60}:{sec % 60:02d}"


plt.rcParams.update({"font.family": ["Noto Sans", "DejaVu Sans"], "font.size": 9,
                     "axes.edgecolor": HEX["muted"], "axes.labelcolor": HEX["navy"],
                     "xtick.color": HEX["navy"], "ytick.color": HEX["navy"], "axes.unicode_minus": True})

# ---------------------------------------------------------------- 1 title
s = prs.slides.add_slide(BLANK); n_slide += 1
box(s, 0.62, 0.55, 0.09, 1.0, TEAL)
text(s, 0.85, 0.5, 9.5, 1.2, ["AI-Driven Multi-Objective Optimization", "of a Medical Injection-Moulding Line"], 30, NAVY, True)
s.shapes.add_picture(io.BytesIO(LOGO), Emu(9966960), Emu(274320), height=Emu(415777))
text(s, 0.85, 2.0, 11, 0.4, "Demo video, run instructions and packaging status, with the final results", 18, MUTED)
text(s, 0.85, 2.45, 11, 0.4, "Simulated case study: Gerresheimer medical-plastics plant, Pfreimd (Bavaria)", 15, TEAL, True)
for i, (h, b) in enumerate([("✓  DEMO VIDEO", f"{duration()} min, recorded from real runs"),
                            ("✓  RUN INSTRUCTIONS", "Online, installed CLI or from a clone"),
                            ("✓  PACKAGE v1.0.0", f"Wheel + CLI, built in CI; {C['n_tests']} tests green")]):
    card(s, 0.85 + i * 3.85, 3.05, 3.6, 1.35, h, b)
text(s, 0.85, 4.85, 11, 0.4, "MDM2 Case Study: Intelligent Systems in Production  |  22 Dec 2026", 15, TEAL, True)
text(s, 0.85, 5.3, 11, 0.6, "Supervised by Hamidreza Heidari, PhD  •  Team: Kuriakose Vettikattil Raju (Team Lead), "
     "Mahesh Koduri, Saurabhkumar Mahant", 12, NAVY)

# ---------------------------------------------------------------- 2 where we are
s = slide("Where We Are")
table(s, 0.75, 1.45, 6.9, [
    ["Milestone", "Content", "Status"],
    ["20 Oct", "Proposal and concept", "done"],
    ["24 Nov", "Methodology, sensitivity, tests, issues board", "done"],
    ["8 Dec", "Live code session, dashboard, Morris", "done"],
    ["22 Dec", "Demo video, run instructions, packaging", "today"],
    ["12 Jan", "Final report (IEEE) and presentation", "next"],
], [1.1, 4.6, 1.2], 12, 0.42, bold_rows=(4,))
text(s, 0.75, 4.2, 6.9, 0.35, "The question", 15, TEAL, True)
text(s, 0.75, 4.6, 6.9, 1.8, [
    f"Can a predictive policy (PRED-MO) run a {C['n_presses']}-press clean-room moulding plant with shorter lead "
    "times, less energy and less maintenance than fixed rules?",
    f"{C['n_policies']} policies, the same {C['n_seeds']} held-out scenarios each (seeds {C['test_seeds']}), "
    "paired t-tests"], 13)
text(s, 8.0, 1.45, 4.6, 0.35, "PRED-MO vs tuned wear rule, base demand", 14, TEAL, True)
for i, (k, lab) in enumerate((("lead_time_h", "lead time"), ("kwh_per_1000_good", "energy per good part"),
                              ("eur_per_1000_good", "energy cost per good part"), ("maintenance_h", "maintenance time"))):
    box(s, 8.0, 1.95 + i * 1.12, 4.6, 0.98, CARD)
    text(s, 8.15, 2.0 + i * 1.12, 2.0, 0.6, f"{C[f'vsrule|base|{k}']} %", 26, TEAL, True)
    text(s, 10.25, 2.08 + i * 1.12, 2.3, 0.8, [lab, C[f"vsrule_p|base|{k}"]], 12)

# ---------------------------------------------------------------- 3 demo video
s = slide("Demo Video")
movie = s.shapes.add_movie(str(video), emu(0.75), emu(1.4), emu(7.6), emu(7.6 * 9 / 16),
                           poster_frame_image=poster(), mime_type="video/mp4")
text(s, 8.65, 1.4, 4.0, 0.35, f"{duration()} min, no cuts in the numbers", 15, TEAL, True)
text(s, 8.65, 1.85, 4.0, 3.2, [
    "1  Install and run the tests",
    f"2  Live demo: one {C['horizon_wk']}-week scenario, five policies, dispatch trace",
    "3  Dashboard: scenario switcher, press Gantt, queues",
    "4  Tuned weights and the 100-seed evidence on the same page",
    "5  Decision trace: why PRED-MO picked an order"], 12)
text(s, 8.65, 4.55, 4.0, 1.0, ["Recorded from real runs of the released package. "
                               "Click the video to play; the same file is attached to the GitHub release."], 11, MUTED)
link(s, 8.65, 5.6, 4.0, "Release v1.0.0 (video + wheel)", RELEASE)

# ---------------------------------------------------------------- 4 run instructions
s = slide("Run Instructions")
card(s, 0.75, 1.45, 3.75, 1.5, "A  NO INSTALL", ["Open the live dashboard:", "pfreimd-dashboard.vercel.app",
                                                  "Rebuilt from main on every push"], bsize=12)
link(s, 0.87, 2.62, 3.5, "open", DASH_URL, 11)
card(s, 4.75, 1.45, 3.75, 1.5, "B  INSTALL THE CLI", ["One command with uv (Python 3.12),", "then run it from any folder"],
     bsize=12)
card(s, 8.75, 1.45, 3.85, 1.5, "C  FROM A CLONE", ["Reproduce every result file", "with the pinned uv.lock"], bsize=12)
code(s, 0.75, 3.15, 11.85, 1.05, [
    'uv tool install "git+https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems#subdirectory=simulation"',
    "moulding-sim demo --trace 2                # one scenario, five policies, dispatch trace"], 12)
code(s, 0.75, 4.35, 11.85, 1.75, [
    "git clone https://github.com/MaheshBhushan/Case-Study-Intelligent-Systems && cd Case-Study-Intelligent-Systems/simulation",
    "uv sync --locked && uv run pytest -q          # install pinned versions, run the tests",
    "uv run moulding-sim dashboard --site site     # the four dashboard pages",
    "uv run moulding-sim experiments               # 100 held-out scenarios -> results/summary.md"], 12)
text(s, 0.75, 6.25, 11.85, 0.5, "Full guide with run times, expected output and troubleshooting: simulation/RUN.md",
     12, MUTED)

# ---------------------------------------------------------------- 5 packaging status
s = slide("Packaging Status")
table(s, 0.75, 1.45, 11.85, [
    ["Item", "State", "Evidence"],
    ["Python package moulding-sim 1.0.0", "done", "pyproject.toml, versions pinned in uv.lock"],
    ["Command-line tool", "done", "moulding-sim demo | dashboard | experiments | price-aware | datasheet | "
                                  "ablation | sensitivity | morris | optimize | risk"],
    ["Wheel build + clean install", "done", "CI job 'package': uv build, install into a fresh venv, run the demo"],
    ["Tests", "done", f"{C['n_tests']} tests on GitHub Actions on every push and pull request"],
    ["Tuned settings in the wheel", "done", "results/tuned.json and rule.json ship inside the package (tested equal)"],
    ["Hosted dashboard", "done", "Vercel builds the four scenario pages from main on every push"],
    ["Release v1.0.0", "done", "GitHub release with the wheel, the source archive and the demo video"],
    ["Number check", "done", "tools/verify_numbers.py: reproduces runs, recomputes statistics, checks every number"],
], [3.4, 1.0, 7.45], 12, 0.5)

# ---------------------------------------------------------------- 6 tuned weights
s = slide("PRED-MO Final Settings: The Tuned Weights")
table(s, 0.75, 1.45, 7.3, [
    ["Setting", "Value", "Meaning"],
    ["w_due", C["w_due"], "weight on due-date slack (days)"],
    ["w_setup", C["w_setup"], "weight on changeover time (min / 255)"],
    ["w_spt", C["w_spt"], "weight on processing time (days)"],
    ["w_risk", C["w_risk"], "weight on predicted failure risk"],
    ["pm_threshold", C["pm_threshold"], "PM when predicted risk for the next shift ≥ value"],
    ["idle_off", f"{C['idle_off']} min", "idle press switches off after this time"],
], [1.6, 1.1, 4.6], 12, 0.45)
code(s, 0.75, 4.85, 7.3, 0.55, C["score"] + "   (lowest wins)", 12)
text(s, 0.75, 5.55, 7.3, 1.2, [
    f"pm_threshold is a tuned cut-off on the forest's score, not a calibrated probability (the forest is trained "
    f"with balanced class weights).",
    "Ablation: w_risk = 0 changes nothing measurable. With the wear rule deciding PM instead, "
    f"{C['abl_share_lead']} % of the lead-time gain and {C['abl_share_energy']} % of the energy gain remain (base)."],
    11, MUTED)
card(s, 8.35, 1.45, 4.25, 2.45, "HOW THEY WERE CHOSEN", [
    f"NSGA-II (Optuna): {C['generations']} generations × {C['population']} = {C['trials']} trials",
    f"{C['n_objectives']} objectives: lead time, energy per good part, maintenance time",
    f"{C['pareto_size']} Pareto-optimal settings; we take the one closest to the ideal point",
    f"Training seeds {C['train_seeds']} only (base + high demand)"], bsize=11)
card(s, 8.35, 4.1, 4.25, 2.3, "FAIR OPPONENT: SETUP+PM", [
    "Setup-aware dispatch + PM rule, no ML",
    f"wear_limit = {C['wear_limit']} min of AI4I tool wear",
    f"fouling_limit = {C['fouling_limit']} K (never reached)",
    "Grid search on the same training seeds"], dark=True, bsize=11)

# ---------------------------------------------------------------- 7 results table
s = slide(f"Results: {C['n_seeds']} Held-Out Scenarios")
rows = [["Scenario", "Policy", "Lead time h", "On time %", "kWh/1k good", "EUR/1k good", "OEE", "Escaped ppm",
         "Maint. h"]]
for sc in SCENARIOS:
    for pol in ("FCFS", "SETUP+PM", "PRED-MO"):
        k = f"{sc}|{pol}"
        rows.append([sc, pol, f"{C['lead|' + k]} ± {C['leadci|' + k]}", C["ontime|" + k], C["kwh|" + k],
                     C["eur|" + k], C["oee|" + k], C["ppm|" + k], C["maint|" + k]])
table(s, 0.75, 1.4, 11.85, rows, [1.1, 1.4, 1.5, 1.2, 1.35, 1.35, 1.05, 1.45, 1.45], 12, 0.43,
      bold_rows=(3, 6, 9))
text(s, 0.75, 5.85, 11.85, 0.9, [
    f"Means over seeds {C['test_seeds']}; ± is the 95 % confidence interval. 'harsh' (faster wear) was never used "
    "for tuning. Full table with SPT and SETUP: simulation/results/summary.md.",
    f"SPT is the strongest lead-time rule: PRED-MO's lead time is {C['vsspt|base|lead_time_h']} % at base "
    f"({C['vsspt_p|base|lead_time_h']}) and {C['vsspt|high|lead_time_h']} % at high demand "
    f"({C['vsspt_p|high|lead_time_h']}, not significant), while its energy changes by {C['spt_energy_range']} and "
    f"its maintenance time by {C['spt_maint_range']} against SPT (base, high, harsh; p < 0.001)."],
    11, MUTED)

# ---------------------------------------------------------------- 8 paired tests
s = slide("PRED-MO vs the Tuned Wear Rule: Paired t-Tests")
kp = [("lead_time_h", "lead time"), ("kwh_per_1000_good", "energy /\ngood part"),
      ("eur_per_1000_good", "energy cost /\ngood part"), ("maintenance_h", "maintenance\ntime"),
      ("escaped_ppm", "escaped\ndefects")]
fig, ax = plt.subplots(figsize=(7.4, 3.9), dpi=200)
wbar = 0.26
for i, (sc, col) in enumerate(zip(SCENARIOS, (HEX["teal"], HEX["navy"], HEX["amber"]))):
    vals = [pair("SETUP+PM", k, sc)["rel_change_%"] for k, _ in kp]
    sig = [pair("SETUP+PM", k, sc).p_value < 0.05 for k, _ in kp]
    for j, (v, sg) in enumerate(zip(vals, sig)):
        ax.bar(j + (i - 1) * wbar, v, wbar, color=col, alpha=1 if sg else 0.35, label=sc if j == 0 else None)
ax.axhline(0, color=HEX["muted"], lw=0.8)
ax.set_xticks(range(len(kp)), [lab for _, lab in kp])
ax.set_ylabel("PRED-MO minus SETUP+PM (%)")
ax.spines[["top", "right"]].set_visible(False)
ax.legend(frameon=False, ncol=3, loc="lower left")
ax.set_title("Below zero = PRED-MO better; faded bar = not significant (p ≥ 0.05)", fontsize=9, color=HEX["muted"])
picture(s, fig, 0.6, 1.35, 7.6)
text(s, 8.55, 1.45, 4.1, 0.35, "What the tests show", 15, TEAL, True)
text(s, 8.55, 1.9, 4.1, 4.6, [
    f"Lead time {C['lead_gain_range']} % shorter in base, high and harsh",
    f"Energy per good part {C['energy_gain_range']} % lower; energy cost follows it",
    f"Escaped defects {C['ppm_gain_range']} % lower",
    f"All of these: {C['others_p_text']}",
    f"Maintenance time: {C['maint_vs_rule_range']}, significant only at {C['maint_sig_scenarios']} demand "
    f"({C['maint_sig_p']})",
    f"Both PM policies cut maintenance time by {C['pm_cut_range']} % against reactive FCFS"], 12)

# ---------------------------------------------------------------- 9 robustness
s = slide("Robustness: Sensitivity, Morris and Datasheet Power")
card(s, 0.75, 1.45, 3.85, 4.9, "ONE AT A TIME", [
    f"{C['sens_params']} assumed parameters at a low and a high value, plus the base case: {C['sens_levels']} levels, "
    f"{C['sens_seeds']} seeds each",
    f"Lead time: {C['sens_lead_range']} at every level (not significant at {C['sens_lead_not_sig']})",
    f"Energy: {C['sens_energy_range']} at every level",
    f"Maintenance flips with the assumptions: repairs ×{C['sens_repair_time_lo']} {C['sens_maint_rep_lo']} %, "
    f"×{C['sens_repair_time_hi']} {C['sens_maint_rep_hi']} %; PM {C['sens_pm_duration_lo']} min "
    f"{C['sens_maint_pm_lo']} %, {C['sens_pm_duration_hi']} min {C['sens_maint_pm_hi']} %"], bsize=12)
card(s, 4.8, 1.45, 3.85, 4.9, "MORRIS SCREENING", [
    f"{C['morris_traj']} trajectories × {C['morris_seeds']} seeds over all {C['sens_params']} parameters at once",
    f"Averaged over the box PRED-MO is {C['morris_lead_gap'].lstrip(MINUS)} h faster",
    f"Largest effect on the lead-time gap: {C['morris_top_lead']}",
    f"Maintenance gap: {C['morris_top_maint']} and {C['morris_second_maint'].replace('_', ' ')}",
    f"σ/μ* > 1 for all {C['morris_nz_lead']} parameters that move the lead-time gap: non-linear effects or "
    f"interactions (with {C['morris_seeds']} seeds, partly noise)"], bsize=12)
card(s, 8.85, 1.45, 3.75, 4.9, "DATASHEET POWER (#9)", [
    f"Datasheets: average running power is about half of our busy power ({C['model_kw']} kW)",
    f"Re-run at {C['ds_scale_kw']} kW, {C['n_seeds']} seeds:",
    f"kWh/1k good: SETUP+PM {C['ds_kwh|SETUP+PM']}, PRED-MO {C['ds_kwh|PRED-MO']}",
    f"PRED-MO vs rule: lead time {C['ds|lead_time_h']} %, energy {C['ds|kwh_per_1000_good']} % "
    f"({C['ds_p|kwh_per_1000_good']}), maintenance {C['ds|maintenance_h']} %",
    f"{C['ps_rows']} parameters checked: simulation/docs/PARAMETER_SOURCES.md"], dark=True, bsize=12)

# ---------------------------------------------------------------- 10 price-aware
s = slide("New Experiment: Price-Aware Timing (PRED-MO-P)")
text(s, 0.75, 1.45, 11.85, 0.8, [
    f"In peak-price hours (≥ {C['peak_price']} EUR/MWh: {C['peak_hours']}) an idle press switches off at once, "
    f"and PM is brought forward at {C['pm_early_pct']} % of the risk threshold. All other settings are PRED-MO's; "
    "nothing was re-tuned."], 13)
rows = [["Scenario", "EUR / 1k good", "Avg. press price", "kWh / 1k good", "Lead time", "Maint. time", "PM stops"]]
for sc in SCENARIOS:
    rows.append([sc] + [f"{C[f'pa|{sc}|{k}']} %" for k in ("eur_per_1000_good", "press_eur_per_mwh",
                                                             "kwh_per_1000_good", "lead_time_h", "maintenance_h",
                                                             "pm_events")])
table(s, 0.75, 2.45, 11.85, rows, [1.6, 1.75, 1.9, 1.75, 1.6, 1.65, 1.6], 12, 0.45)
text(s, 0.75, 4.45, 11.85, 0.35, "PRED-MO-P minus PRED-MO, paired over the 100 held-out seeds per scenario", 11, MUTED)
card(s, 0.75, 4.95, 11.85, 1.4, "TAKE-AWAY", [
    f"At base demand: energy cost {C['pa|base|eur_per_1000_good']} % ({C['pa_p|base|eur_per_1000_good']}), "
    f"maintenance time {C['pa|base|maintenance_h']} % ({C['pa_p|base|maintenance_h']}). "
    "A fixed day-ahead tariff barely rewards shifting load; PM timing would have to be tuned jointly with the "
    "threshold. PRED-MO stays the recommended policy."], dark=True, bsize=13)

# ---------------------------------------------------------------- 11 dashboard
s = slide("Dashboard: Four Scenarios, Weights and Evidence")
s.shapes.add_picture(shot("index.html", "mid-only", 1120), emu(0.75), emu(1.3), height=emu(5.6))
text(s, 7.2, 1.4, 5.4, 0.35, "pfreimd-dashboard.vercel.app", 14, TEAL, True)
text(s, 7.2, 1.9, 5.4, 4.4, [
    f"Scenario switcher: low, base, high, harsh (one {C['horizon_wk']}-week run each, seed 100)",
    "Settings panel: the weights and thresholds the run actually used, read from the policy objects",
    "Evidence panel: the 100-seed means and paired tests for the selected scenario, read from results/",
    "Press Gantt, queues and decision trace as on 8 Dec",
    "Footer: the commit the page was built from"], 12)
link(s, 7.2, 6.25, 5.4, "Open the live dashboard", DASH_URL, 13)

# ---------------------------------------------------------------- 12 limits and next
s = slide("Limitations and Next Steps")
card(s, 0.75, 1.45, 5.8, 4.9, "LIMITATIONS", [
    "•  No real plant data: Gerresheimer publishes none; AI4I 2020 is a milling dataset used as a stand-in",
    "•  Datasheets: busy power, mould change, screw repair and small-part cycle times sit above public figures; "
    f"{C['ps_no_source']} of {C['ps_rows']} parameters have no public source",
    "•  HVAC is a fixed load, so plant-level energy differences stay small",
    "•  Lot sizes are not in the sensitivity analysis"], bsize=12)
card(s, 6.8, 1.45, 5.8, 4.9, "NEXT → 12 JAN", [
    "•  Final report in the IEEE template (#10)",
    "•  Decide whether to adopt the datasheet values as the new base case (needs a re-tune)",
    "•  Final presentation",
    "•  Optional: tune price-aware timing together with the PM threshold"], dark=True, bsize=12)

# ---------------------------------------------------------------- 13 thank you
s = prs.slides.add_slide(BLANK); n_slide += 1
box(s, 0.62, 2.0, 0.09, 1.0, TEAL)
text(s, 0.85, 1.95, 11, 1.0, "Thank you. Questions?", 36, NAVY, True)
s.shapes.add_picture(io.BytesIO(LOGO), Emu(9966960), Emu(274320), height=Emu(415777))
link(s, 0.85, 3.4, 11, f"Code: {REPO}", REPO, 16)
link(s, 0.85, 3.9, 11, f"Dashboard: {DASH_URL}", DASH_URL, 16)
link(s, 0.85, 4.4, 11, f"Release with video and wheel: {RELEASE}", RELEASE, 16)
text(s, 0.85, 5.3, 11, 0.6, "Kuriakose Vettikattil Raju (Team Lead)  •  Mahesh Koduri  •  Saurabhkumar Mahant", 13, MUTED)

prs.save(out)
print("saved", out, f"({n_slide} slides)")
