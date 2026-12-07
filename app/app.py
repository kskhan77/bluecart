"""Blue Cart Check: does this item go in Flint's blue recycling cart?

A small web app (Gradio). Upload or take one photo of one item and get one of four answers with a confidence score.
It is made for phones: the page shows a QR code (it can be printed as a poster). Scanning it opens the same page in
the phone browser, where one big button opens the camera and the answer appears as soon as the photo is taken.

    python app/app.py                    # http://localhost:7860
    PORT=8080 python app/app.py          # another port (Cloud Run sets PORT itself)

Every Gradio app also has an API: see "Use via API" at the bottom of the page, or the snippet in the README.
Settings (environment variables, all optional):
    PORT                   port to listen on (default 7860)
    BLUECART_PUBLIC_URL    the public address of the app, used for the QR code (default: the address in the browser)
    BLUECART_MODEL_REPO    Hugging Face model repository to load the model files from (default: app/model/)
    BLUECART_THREADS       CPU threads for one prediction
    BLUECART_RECENT_DIR    folder for the "Recently checked" photos (default: app/recent/, not in git)
"""
import base64
import hashlib
import io
import json
import os
import sys
import threading
import time
from pathlib import Path

import gradio as gr
import segno

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from predictor import LABEL_TEXT, MAX_ITEMS, BadInput, NotAnItem, Predictor  # noqa: E402

predictor = Predictor(threads=int(os.environ.get("BLUECART_THREADS", "0")) or None)
try:                                                   # warm-up: the first prediction is slow, so make it before any visitor does
    predictor.predict(str(HERE / "examples" / "1_accepted.jpg"))
    predictor.find_items(str(HERE / "examples" / "2_accepted_after_prep.jpg"))
except Exception as e:
    print(f"warm-up skipped: {e}")
EXAMPLES = [[str(p)] for p in sorted((HERE / "examples").glob("*.jpg"))]
BLUE, MAIZE = "#00274C", "#FFCB05"                 # University of Michigan colours
RECENT_DIR = Path(os.environ.get("BLUECART_RECENT_DIR", "") or HERE / "recent")
RECENT_KEEP = 15                                   # the newest 15 checks are shown; older ones are deleted from the disk
RECENT_LOCK = threading.Lock()
SHARE_TEXT = "Show my photo and its answer under “Recently checked” (every visitor can see it; newest 15 only). Untick to keep it private."
LEARN_TEXT = "Keep my photo with my feedback so the team can improve the model (team only, never shown publicly)"
FEEDBACK_PHOTOS_MAX = 3000                         # stop keeping feedback photos after this many (disk space)
FEEDBACK_FILE = Path(os.environ.get("BLUECART_FEEDBACK_FILE", "") or HERE / "feedback" / "feedback.jsonl")
RULES_URL = "https://www.cityofflint.com/recycling/"
AGAIN = '<label for="bcc-camera-input" class="bcc-again">📷 Scan another item</label>'
# label -> solid colour of the big answer block and whether its text is dark
SOLID = {"accepted": ("#1E8E4A", False), "accepted_after_prep": ("#F2B705", True), "not_accepted": ("#C73A3A", False),
         "cannot_determine": ("#5A6678", False)}
# what to do next, per answer
NEXT = {"accepted": ["Put it in the blue cart loose, not in a bag.", "Keep it empty, clean and dry."],
        "accepted_after_prep": ["Empty it: no food or liquid left.", "Rinse it and let it dry.", "Flatten boxes; take items out of bags.",
                                "Then put it in the blue cart, loose."],
        "not_accepted": ["Keep it out of the blue cart.", "Put it in the trash.",
                         "Bags, batteries and electronics: use a store or city drop-off instead."],
        "cannot_determine": ["Take the photo again, closer, with only this item in the picture.", "Use a plain background and good light."]}
# label -> (icon, text colour, background, border) for the answer card
STYLE = {"accepted": ("✓", "#0B5D2A", "#E8F6EC", "#1E8E4A"), "accepted_after_prep": ("≈", "#7A4D00", "#FFF6D6", "#E0A800"),
         "not_accepted": ("✕", "#8A1C1C", "#FDECEC", "#C73A3A"), "cannot_determine": ("?", "#3C4758", "#EEF1F5", "#7B8799")}

CART = f"""<svg viewBox="0 0 64 64" width="58" height="58" role="img" aria-label="Blue recycling cart">
  <rect x="13" y="6" width="38" height="7" rx="3" fill="{MAIZE}"/>
  <path d="M16 14h32l-4 37a4 4 0 0 1-4 4H24a4 4 0 0 1-4-4z" fill="#2F65A7" stroke="#fff" stroke-width="2"/>
  <circle cx="23" cy="56" r="5" fill="{MAIZE}" stroke="{BLUE}" stroke-width="2"/>
  <g fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">
    <path d="M32 24l4.5 7.5M27.5 31.5L32 24M25.5 36l-2 3.5h7M38.5 36l2 3.500h-7"/>
  </g></svg>"""
TIP = '<div class="bcc-tip">📸 <b>For a good answer:</b> one item · fill the frame · plain background · good light</div>'


def header_html(qr=""):
    """The page header. `qr` is the QR-code block for phones (added once the page knows its own address)."""
    return (f'<div class="bcc-header"><div class="bcc-logo">{CART}</div>'
            f'<div class="bcc-head-text"><div class="bcc-title">Blue Cart Check</div>'
            f'<div class="bcc-sub">Does this item go in Flint\'s blue recycling cart?</div>'
            f'<div class="bcc-course">University of Michigan-Flint · ARI 410/510 Machine Learning · Group 2 · Fall 2026</div></div>{qr}</div>{TIP}')


EMPTY = """<div class="bcc-card bcc-empty"><div class="bcc-card-title">Your answer will appear here</div>
<div>Upload a photo, take one with your camera, or tap one of the examples.</div></div>"""
CSS = f"""
.gradio-container {{max-width: 1240px !important; margin: 0 auto !important;}}
.bcc-head-text {{min-width:0;}}
#bcc-main {{align-items:flex-start;}}
#bcc-extras {{gap:10px;}}
.bcc-print-link {{display:inline-block; margin-top:6px; cursor:pointer; background:{MAIZE}; color:{BLUE}; font-weight:800; font-size:12.5px;
  border-radius:999px; padding:4px 12px; user-select:none;}}
.bcc-print-link:hover {{filter:brightness(.95);}}
body.bcc-busy #bcc-answer {{opacity:.18; filter:blur(3px); transition:opacity .25s, filter .25s;}}
#bcc-answer {{transition:opacity .35s, filter .35s;}}
.bcc-scan-text {{position:absolute; left:0; right:0; bottom:16px; z-index:32; text-align:center; pointer-events:none; color:#7FE9FF;
  font:700 14px/1.2 ui-monospace, Consolas, monospace; letter-spacing:3px; text-shadow:0 0 8px #00D5FF;}}
.bcc-scan-text small {{display:block; margin:8px auto 0; width:62%; height:4px; border-radius:4px; background:rgba(127,233,255,.25); overflow:hidden;}}
.bcc-scan-text small::after {{content:""; display:block; height:100%; width:100%; background:#7FE9FF; box-shadow:0 0 10px #00D5FF;
  transform-origin:left; animation:bcc-fill 2.8s linear both;}}
@keyframes bcc-fill {{from {{transform:scaleX(0);}} to {{transform:scaleX(1);}}}}
#bcc-recent .grid-container button, #bcc-recent .grid-wrap button {{position:relative; cursor:pointer;}}
#bcc-recent .grid-wrap {{overflow:visible !important; max-height:none !important; height:auto !important; padding-top:38px;}}
#bcc-recent .grid-container {{display:grid !important; grid-template-columns:repeat(5, minmax(0, 1fr)) !important; width:100% !important; gap:8px !important; height:auto !important;}}
#bcc-recent .grid-container .gallery-item, #bcc-recent .grid-container button {{width:100% !important; height:auto !important; aspect-ratio:1;}}
#bcc-recent .grid-container > button::before, #bcc-recent .grid-wrap .thumbnail-item::before {{content:"↻ Scan again"; position:absolute; right:5px; top:5px; z-index:3;
  background:{BLUE}; color:#fff; font-size:10.5px; font-weight:800; padding:3px 7px; border-radius:999px; border:1.5px solid {MAIZE};
  box-shadow:0 1px 5px rgba(0,0,0,.4); line-height:1.2;}}
.bcc-header {{display:flex; gap:16px; align-items:center; background:{BLUE}; color:#fff; padding:18px 22px; border-radius:14px;
  border-bottom:6px solid {MAIZE};}}
.bcc-logo {{background:#fff; border-radius:14px; padding:6px; line-height:0; flex:none;}}
.bcc-title {{font-size:30px; font-weight:800; letter-spacing:.2px; color:#fff; line-height:1.1;}}
.bcc-sub {{font-size:17px; color:{MAIZE}; font-weight:600; margin-top:2px;}}
.bcc-course {{font-size:12.5px; color:#C9D6E6; margin-top:4px;}}
.bcc-steps {{display:none;}}
.bcc-steps span {{background:#EEF3F9; color:{BLUE}; border-radius:999px; padding:6px 14px 6px 6px; font-size:14px;}}
.bcc-steps span > b:first-child {{display:inline-block; width:24px; height:24px; line-height:24px; text-align:center; border-radius:50%;
  background:{BLUE}; color:{MAIZE}; margin-right:6px;}}
.bcc-tip {{margin-top:10px; background:#FFF8DC; border-left:5px solid {MAIZE}; border-radius:8px; padding:8px 12px; color:{BLUE}; font-size:14.5px;}}
.bcc-result {{border-radius:16px; overflow:hidden; border:2px solid; background:#fff; color:#1B2533; font-size:16px; line-height:1.45;}}
.bcc-big {{padding:22px 20px 18px; display:flex; flex-direction:column; align-items:center; text-align:center; gap:4px;}}
.bcc-big-icon {{width:64px; height:64px; border-radius:50%; background:rgba(255,255,255,.22); display:flex; align-items:center; justify-content:center;
  font-size:38px; font-weight:800; line-height:1;}}
.bcc-big-word {{font-size:38px; font-weight:900; letter-spacing:.3px; line-height:1.1;}}
.bcc-big-conf {{font-size:15px; opacity:.95;}}
.bcc-big-conf code {{background:rgba(0,0,0,.14); color:inherit; padding:1px 7px; border-radius:6px;}}
.bcc-body {{padding:14px 18px 16px;}}
.bcc-why {{background:#F1F5FA; border-left:5px solid {BLUE}; border-radius:8px; padding:9px 12px; margin-bottom:12px;}}
.bcc-next-title {{font-weight:800; color:{BLUE}; margin-bottom:2px;}}
.bcc-next {{margin:0 0 10px 0; padding-left:22px;}} .bcc-next li {{margin:2px 0;}}
.bcc-two {{border:2px dashed #B8860B; background:#FFFBEA; border-radius:10px; padding:10px 12px; margin-bottom:12px;}}
.bcc-two-row {{display:flex; gap:8px; margin:8px 0 6px;}}
.bcc-two-row div {{flex:1; border-radius:10px; padding:8px 10px; text-align:center; font-weight:800; color:#fff;}}
.bcc-two-row div small {{display:block; font-weight:600; opacity:.95;}}
.bcc-again {{display:block; text-align:center; cursor:pointer; background:{MAIZE}; color:{BLUE}; font-weight:800; font-size:18px; border-radius:12px;
  padding:14px 10px; margin-top:6px; user-select:none;}}
.bcc-again:hover {{filter:brightness(.96);}}
.bcc-rules {{display:block; text-align:center; margin-top:10px; font-size:14px;}} .bcc-rules a {{color:#2F65A7;}}
.bcc-tally {{background:#EEF3F9; color:{BLUE}; border-radius:10px; padding:8px 12px; font-size:14.5px;}}
.bcc-thanks {{color:#0B5D2A; font-weight:700; font-size:14.5px; padding:6px 2px;}}
#bcc-vote button {{min-height:46px; font-weight:700;}}
.bcc-card {{border-radius:14px; padding:18px 20px; border:2px solid; font-size:16px; line-height:1.45;}}
.bcc-empty {{border-style:dashed; border-color:#B8C4D4; color:#3C4758; background:#F7F9FC;}}
.bcc-card-title {{font-size:26px; font-weight:800; display:flex; align-items:center; gap:12px; margin-bottom:4px;}}
.bcc-icon {{display:inline-flex; width:42px; height:42px; border-radius:50%; align-items:center; justify-content:center; color:#fff;
  font-size:24px; flex:none;}}
.bcc-meta {{font-size:14px; opacity:.9; margin-bottom:8px;}}
.bcc-meta code {{background:rgba(0,0,0,.07); padding:1px 6px; border-radius:6px; color:inherit;}}
.bcc-warn {{margin-top:10px; padding:8px 12px; border-radius:10px; background:#fff; border:1px dashed currentColor; font-size:14.5px;}}
.bcc-time {{margin-top:10px; font-size:12.5px; opacity:.75;}}
.bcc-qr {{display:flex; gap:12px; align-items:center; margin-left:auto; flex:none; color:#fff; font-size:13px; line-height:1.35;
  background:rgba(255,255,255,.08); border:1px solid rgba(255,203,5,.55); border-radius:12px; padding:8px 14px 8px 8px;}}
.bcc-qr svg {{flex:none; width:92px; height:92px; border-radius:8px; background:#fff; padding:4px;}}
.bcc-qr-title {{font-size:15.5px; font-weight:800; color:#fff;}}
.bcc-qr-badge {{display:inline-block; background:{MAIZE}; color:{BLUE}; font-weight:800; font-size:10.5px; letter-spacing:.8px; border-radius:999px;
  padding:2px 9px; margin-bottom:3px;}}
#bcc-camera {{display:none;}}
.bcc-qr a {{color:#C9D6E6; word-break:break-all; display:block; font-size:12px;}}
.bcc-qr i {{display:block; font-size:11px; color:#C9D6E6; max-width:210px;}}
.bcc-foot {{font-size:12.5px; color:#5A6678; text-align:center; margin-top:6px;}}
#bcc-go {{background:{BLUE} !important; color:#fff !important; border:0 !important; font-weight:700; font-size:17px; min-height:52px;}}
#bcc-go:hover {{background:#0B3A6B !important;}}
#bcc-clear {{min-height:52px;}}
#bcc-share, #bcc-learn {{background:#EEF3F9 !important; border:1.5px solid #B8C4D4 !important; border-radius:10px; padding:8px 10px !important;}}
#bcc-share label span, #bcc-learn label span {{font-size:13.5px; color:{BLUE}; font-weight:600;}}
#bcc-share input, #bcc-learn input {{width:20px; height:20px; border:2px solid {BLUE} !important;}}
.bcc-ask {{font-weight:800; color:{BLUE}; font-size:15.5px; padding:4px 2px 0;}}
#bcc-fix button {{min-height:46px; font-weight:800; color:#fff !important; border:0 !important; min-width:46% !important;}}
#bcc-fix-accepted {{background:#1E8E4A !important;}} #bcc-fix-accepted_after_prep {{background:#F2B705 !important; color:{BLUE} !important;}}
#bcc-fix-not_accepted {{background:#C73A3A !important;}} #bcc-fix-cannot_determine {{background:#5A6678 !important;}}
#bcc-recent .caption-label {{font-weight:700; font-size:11.5px; max-width:96%; padding:2px 6px;}}
.bcc-multi {{border:2px solid {BLUE}; border-radius:16px; overflow:hidden; background:#fff;}}
.bcc-multi-head {{background:{BLUE}; color:#fff; padding:12px 16px; font-size:19px; font-weight:800;}}
.bcc-multi-head small {{display:block; color:{MAIZE}; font-weight:600; font-size:14px;}}
.bcc-pick {{position:absolute; opacity:0; pointer-events:none;}}
.bcc-stage {{position:relative; line-height:0; background:#0A1626;}}
.bcc-stage img {{width:100%; height:auto; display:block;}}
.bcc-box {{position:absolute; cursor:pointer; border-radius:10px; box-sizing:border-box; border:2px solid rgba(255,255,255,.9);
  box-shadow:0 0 0 2px var(--c), 0 0 14px var(--c), inset 0 0 18px rgba(255,255,255,.12);
  animation:bcc-pop .5s cubic-bezier(.2,1.4,.4,1) both; animation-delay:var(--d);}}
.bcc-box:hover {{background:rgba(255,255,255,.12);}}
.bcc-preview {{position:absolute; inset:0; width:100%; height:100%; object-fit:contain; background:#0A1626; z-index:29; border-radius:inherit;}}
#bcc-scan-overlay {{position:fixed; inset:0; z-index:9999; background:radial-gradient(circle at 50% 38%, #12477F, {BLUE} 70%); color:#fff; cursor:pointer;
  display:flex; flex-direction:column; align-items:center; justify-content:center; gap:18px; text-align:center; padding:24px; user-select:none;}}
.bcc-ov-title {{font-size:22px; font-weight:800; color:{MAIZE}; letter-spacing:.4px;}}
.bcc-ov-ring {{width:170px; height:170px; border-radius:50%; background:{MAIZE}; display:flex; align-items:center; justify-content:center;
  box-shadow:0 0 0 0 rgba(255,203,5,.6); animation:bcc-pulse 1.6s ease-out infinite;}}
.bcc-ov-ring span {{font-size:78px; line-height:1;}}
.bcc-ov-big {{font-size:27px; font-weight:900; line-height:1.2; max-width:320px;}}
.bcc-ov-sub {{font-size:16px; color:#C9D6E6; max-width:300px; line-height:1.4;}}
.bcc-ov-skip {{margin-top:14px; font-size:14.5px; color:#C9D6E6; text-decoration:underline; padding:10px 16px;}}
@keyframes bcc-pulse {{to {{box-shadow:0 0 0 34px rgba(255,203,5,0);}}}}
.bcc-missed {{padding:6px 14px 0; font-size:13px; color:#3C4758;}}
.bcc-chip {{position:absolute; left:4px; top:4px; max-width:calc(100% - 8px); overflow:hidden; text-overflow:ellipsis; display:inline-flex; align-items:center; gap:5px; white-space:nowrap;
  background:var(--c); color:var(--ink); font-size:13.5px; font-weight:800; line-height:1; padding:4px 10px 4px 4px; border-radius:999px;
  border:2px solid #fff; box-shadow:0 2px 8px rgba(0,0,0,.45);}}
.bcc-chip.low {{}}
.bcc-chip i {{display:inline-flex; width:24px; height:24px; border-radius:50%; background:#fff; align-items:center; justify-content:center; flex:none;
  font-style:normal; font-size:15px; color:var(--c);}}
.bcc-chip i svg {{width:19px; height:19px;}}
.bcc-legend {{display:flex; flex-wrap:wrap; gap:6px 14px; padding:9px 14px; font-size:13.5px; color:#1B2533; background:#F1F5FA; line-height:1.3;}}
.bcc-legend span {{display:inline-flex; align-items:center; gap:6px;}}
.bcc-legend b {{display:inline-block; width:14px; height:14px; border-radius:50%;}}
.bcc-tabs {{display:flex; flex-wrap:wrap; gap:6px; padding:10px 12px 4px;}}
.bcc-tabs label {{cursor:pointer; border:2px solid var(--c); color:#1B2533; border-radius:999px; padding:5px 12px; font-size:14px; font-weight:700; background:#fff;}}
.bcc-hint {{padding:10px 16px 14px; color:{BLUE}; font-weight:700; font-size:15.5px;}}
.bcc-detail {{display:none; padding:8px 10px 12px;}}
.bcc-detail .bcc-result {{min-height:0 !important;}}
.bcc-detail .bcc-again {{display:none;}}                   /* the card below already has one */
#bccit0:checked ~ .bcc-d0 {{display:block;}}
#bccit0:checked ~ .bcc-stage .bcc-b0 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit0:checked ~ .bcc-tabs .bcc-t0 {{background:var(--c); color:var(--ink);}}
#bccit1:checked ~ .bcc-d1 {{display:block;}}
#bccit1:checked ~ .bcc-stage .bcc-b1 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit1:checked ~ .bcc-tabs .bcc-t1 {{background:var(--c); color:var(--ink);}}
#bccit2:checked ~ .bcc-d2 {{display:block;}}
#bccit2:checked ~ .bcc-stage .bcc-b2 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit2:checked ~ .bcc-tabs .bcc-t2 {{background:var(--c); color:var(--ink);}}
#bccit3:checked ~ .bcc-d3 {{display:block;}}
#bccit3:checked ~ .bcc-stage .bcc-b3 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit3:checked ~ .bcc-tabs .bcc-t3 {{background:var(--c); color:var(--ink);}}
#bccit4:checked ~ .bcc-d4 {{display:block;}}
#bccit4:checked ~ .bcc-stage .bcc-b4 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit4:checked ~ .bcc-tabs .bcc-t4 {{background:var(--c); color:var(--ink);}}
#bccit5:checked ~ .bcc-d5 {{display:block;}}
#bccit5:checked ~ .bcc-stage .bcc-b5 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit5:checked ~ .bcc-tabs .bcc-t5 {{background:var(--c); color:var(--ink);}}
#bccit6:checked ~ .bcc-d6 {{display:block;}}
#bccit6:checked ~ .bcc-stage .bcc-b6 {{border-width:4px; background:rgba(255,255,255,.16); box-shadow:0 0 0 3px var(--c), 0 0 26px 4px var(--c);}}
#bccit6:checked ~ .bcc-tabs .bcc-t6 {{background:var(--c); color:var(--ink);}}
.bcc-pick:checked ~ .bcc-hint {{display:none;}}
@keyframes bcc-pop {{from {{opacity:0; transform:scale(1.35);}} to {{opacity:1; transform:scale(1);}}}}
/* the "scanning" look on the photo while the models work */
#bcc-photo {{position:relative;}}
#bcc-photo.bcc-scanning::before {{content:""; position:absolute; inset:0; z-index:30; pointer-events:none; display:flex; align-items:flex-end;
  justify-content:center; padding-bottom:16px; color:#7FE9FF; font:700 14px/1 ui-monospace, Consolas, monospace; letter-spacing:4px;
  text-shadow:0 0 8px #00D5FF; border-radius:inherit;
  background:
    linear-gradient(#7FE9FF,#7FE9FF) 14px 14px/34px 3px no-repeat, linear-gradient(#7FE9FF,#7FE9FF) 14px 14px/3px 34px no-repeat,
    linear-gradient(#7FE9FF,#7FE9FF) calc(100% - 14px) 14px/34px 3px no-repeat, linear-gradient(#7FE9FF,#7FE9FF) calc(100% - 14px) 14px/3px 34px no-repeat,
    linear-gradient(#7FE9FF,#7FE9FF) 14px calc(100% - 14px)/34px 3px no-repeat, linear-gradient(#7FE9FF,#7FE9FF) 14px calc(100% - 14px)/3px 34px no-repeat,
    linear-gradient(#7FE9FF,#7FE9FF) calc(100% - 14px) calc(100% - 14px)/34px 3px no-repeat, linear-gradient(#7FE9FF,#7FE9FF) calc(100% - 14px) calc(100% - 14px)/3px 34px no-repeat,
    repeating-linear-gradient(0deg, rgba(127,233,255,.10) 0 1px, transparent 1px 26px),
    repeating-linear-gradient(90deg, rgba(127,233,255,.10) 0 1px, transparent 1px 26px),
    radial-gradient(ellipse at center, rgba(0,39,76,.25), rgba(0,20,40,.72));
  animation:bcc-blink 1.1s steps(2) infinite;}}
#bcc-photo.bcc-scanning::after {{content:""; position:absolute; left:0; right:0; top:0; height:26%; z-index:31; pointer-events:none;
  background:linear-gradient(180deg, transparent, rgba(0,213,255,.28) 70%, #BFF6FF 98%, transparent);
  box-shadow:0 10px 28px rgba(0,213,255,.55); animation:bcc-sweep 1.25s cubic-bezier(.5,0,.5,1) infinite alternate;}}
@keyframes bcc-sweep {{from {{transform:translateY(-100%);}} to {{transform:translateY(385%);}}}}
@keyframes bcc-blink {{50% {{color:#DFFBFF;}}}}
@media (prefers-reduced-motion: reduce) {{ #bcc-photo.bcc-scanning::after, .bcc-box {{animation:none;}} }}
@media (max-width: 720px) {{
  .bcc-steps {{display:none;}}                                   /* a phone shows the tip line and the camera button straight away */
  .bcc-result {{min-height:72vh;}} .bcc-big {{padding:34px 16px 26px;}} .bcc-big-word {{font-size:44px;}} .bcc-big-icon {{width:84px; height:84px; font-size:50px;}}
  .bcc-course {{display:none;}}
  .bcc-header {{padding:14px; gap:12px;}} .bcc-title {{font-size:24px;}} .bcc-sub {{font-size:15px;}}
  #bcc-recent .grid-container {{grid-template-columns: repeat(3, minmax(0, 1fr)) !important;}}
  .bcc-qr {{display:none !important;}}                          /* the QR code is for people on a computer */
  #bcc-main {{flex-direction:column !important;}}
  #bcc-left, #bcc-right {{display:contents !important;}}        /* on a phone the answer comes before the examples and the recent list */
  #bcc-extras {{order:5;}}
  #bcc-camera {{display:flex !important; width:100%; min-height:64px; font-size:19px; font-weight:800; background:{MAIZE} !important;
    color:{BLUE} !important; border:0 !important; border-radius:14px;}}   /* on a phone: one big button that opens the camera */
}}
"""
ON_LOAD = """() => { const u = new URL(window.location);
  if (u.searchParams.get('__theme') !== 'light') { u.searchParams.set('__theme', 'light'); window.location.replace(u); return; }
  // Shrink large photos in the browser before they are sent: a 5 MB phone photo becomes about 300 kB, so the answer
  // arrives quickly on slow Wi-Fi. If anything goes wrong the original file is sent unchanged.
  document.addEventListener('change', async (e) => { const i = e.target;
    if (!(i instanceof HTMLInputElement) || i.type !== 'file') return;
    if (i.dataset.bccDone === '1') { i.dataset.bccDone = ''; return; }
    const f = i.files && i.files[0]; if (!f || !f.type.startsWith('image/') || f.size < 700000) return;
    e.stopImmediatePropagation();
    try { const bmp = await createImageBitmap(f, {imageOrientation: 'from-image'}); const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
      const c = document.createElement('canvas'); c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
      c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
      const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.88));
      if (blob && blob.size < f.size) { const dt = new DataTransfer();
        dt.items.add(new File([blob], 'photo.jpg', {type: 'image/jpeg'})); i.files = dt.files; }
    } catch (err) {}
    i.dataset.bccDone = '1'; i.dispatchEvent(new Event('change', {bubbles: true})); }, true);
  // the "scanning" look: starts when a check starts and stays for at least 2.8 s; the answer is revealed when it ends
  const STEPS = ['LOCATING ITEMS', 'IDENTIFYING MATERIAL', 'CHECKING FLINT RULES'], MIN = 2800;
  let t0 = 0, off = null, tick = null;
  const stop = () => { const p = document.querySelector('#bcc-photo'); clearInterval(tick);
    if (p) { p.classList.remove('bcc-scanning'); p.querySelectorAll('.bcc-scan-text, .bcc-preview').forEach(x => x.remove()); }
    const was = document.body.classList.contains('bcc-busy'); document.body.classList.remove('bcc-busy');
    const a = document.querySelector('#bcc-answer'); if (was && a && window.innerWidth <= 720) a.scrollIntoView({behavior: 'smooth', block: 'start'}); };
  window.bccScan = () => { const p = document.querySelector('#bcc-photo'); if (!p) return; t0 = Date.now(); p.classList.add('bcc-scanning');
    document.body.classList.add('bcc-busy');
    let x = p.querySelector('.bcc-scan-text'); if (x) x.remove(); x = document.createElement('div'); x.className = 'bcc-scan-text';
    const w = document.createElement('span'); w.textContent = STEPS[0]; x.appendChild(w); x.appendChild(document.createElement('small')); p.appendChild(x);
    let k = 0; clearInterval(tick); tick = setInterval(() => { k = Math.min(k + 1, STEPS.length - 1); w.textContent = STEPS[k]; }, MIN / STEPS.length);
    if (window.innerWidth <= 720) p.scrollIntoView({behavior: 'smooth', block: 'center'});
    clearTimeout(off); off = setTimeout(stop, 30000); };
  window.bccScanDone = () => { if (!document.body.classList.contains('bcc-busy')) return;
    clearTimeout(off); off = setTimeout(stop, Math.max(0, MIN - (Date.now() - t0))); };
  document.addEventListener('click', (e) => { if (!e.target.closest) return;
    if (e.target.closest('#bcc-go, #bcc-examples img, #bcc-examples button, #bcc-recent .grid-container button, #bcc-recent .thumbnail-item')) window.bccScan();
    if (e.target.closest('.bcc-print-link')) window.bccPoster(); }, true);
  document.addEventListener('change', (e) => { if (!(e.target instanceof HTMLInputElement && e.target.type === 'file' && e.target.files && e.target.files.length)) return;
    const o = document.querySelector('#bcc-scan-overlay'); if (o) o.remove();
    window.bccScan();
    const p = document.querySelector('#bcc-photo'), f = e.target.files[0];      // show the new photo at once, under the scan effect
    if (p && f && f.type.startsWith('image/')) { let v = p.querySelector('.bcc-preview'); if (v) v.remove();
      v = document.createElement('img'); v.className = 'bcc-preview'; v.src = URL.createObjectURL(f); p.appendChild(v); } }, true);
  new MutationObserver((ms) => { if (ms.some(m => m.target.closest && m.target.closest('#bcc-answer'))) window.bccScanDone(); })
    .observe(document.body, {childList: true, subtree: true, characterData: true});
  window.bccPoster = POSTER_FN;
  // the big phone button opens the back camera directly instead of the file list
  let tries = 0; const t = setInterval(() => { const b = document.querySelector('#bcc-camera');
    const i = b && b.previousElementSibling && b.previousElementSibling.tagName === 'INPUT' ? b.previousElementSibling : null;
    if (i) { i.setAttribute('capture', 'environment'); i.setAttribute('accept', 'image/*'); i.id = 'bcc-camera-input'; }
    if (i || ++tries > 40) clearInterval(t); }, 250);
  // Scan mode (the QR code opens the page with ?scan=1): the whole screen is one button that opens the camera.
  // A browser only opens the camera after a tap by the person, so one tap is the minimum.
  if (u.searchParams.get('scan') === '1' && window.matchMedia('(max-width: 900px), (pointer: coarse)').matches) {
    const o = document.createElement('label'); o.id = 'bcc-scan-overlay'; o.setAttribute('for', 'bcc-camera-input');
    o.innerHTML = '<div class="bcc-ov-title">Blue Cart Check</div><div class="bcc-ov-ring"><span>📷</span></div>'
      + '<div class="bcc-ov-big">Tap anywhere to open the camera</div>'
      + '<div class="bcc-ov-sub">Photograph one item. The answer shows in a few seconds.</div><span class="bcc-ov-skip">or open the full page</span>';
    o.addEventListener('click', (e) => { if (e.target.classList.contains('bcc-ov-skip')) { e.preventDefault(); o.remove(); } });
    document.body.appendChild(o); } }"""
PRINT_POSTER = """() => { const svg = document.querySelector('.bcc-qr svg'), link = document.querySelector('.bcc-qr a');
  if (!svg || !link) return; const w = window.open('', '_blank'); if (!w) { alert('Allow pop-ups to print the poster.'); return; }
  w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>Blue Cart Check poster</title><style>
    @page { size: letter portrait; margin: 14mm; } body { font-family: Arial, sans-serif; text-align: center; color: #00274C; margin: 0; }
    .top { background: #00274C; color: #fff; padding: 22px 16px; border-bottom: 10px solid #FFCB05; border-radius: 16px; }
    h1 { font-size: 46px; margin: 0; } .q { font-size: 24px; color: #FFCB05; font-weight: 700; margin-top: 6px; }
    .scan { font-size: 34px; font-weight: 800; margin: 26px 0 10px; } svg { width: 105mm; height: 105mm; border: 3px solid #00274C; border-radius: 12px; padding: 10px; }
    ol { display: inline-block; text-align: left; font-size: 21px; line-height: 1.6; margin: 18px 0 8px; } .url { font-size: 17px; margin-top: 6px; }
    .foot { font-size: 12.5px; color: #555; margin-top: 18px; }</style></head><body>
    <div class="top"><h1>Blue Cart Check</h1><div class="q">Does this item go in Flint's blue recycling cart?</div></div>
    <div class="scan">Scan with your phone camera</div>${svg.outerHTML}
    <div><ol><li>Scan the code. No app to install.</li><li>Tap the screen and photograph <b>one</b> item.</li><li>Read the answer in a few seconds.</li></ol></div>
    <div class="url">${link.textContent}</div>
    <div class="foot">Student project, ARI 410/510 Machine Learning, University of Michigan-Flint, Fall 2026. Not an official service of the City of Flint or the University.</div>
    </body></html>`); w.document.close(); w.focus(); setTimeout(() => w.print(), 400); }"""
ABOUT = """### The four answers
| answer | what it means |
|---|---|
""" + "\n".join(f"| **{name}** (`{l}`) | {advice} |" for l, (name, advice) in LABEL_TEXT.items()) + f"""

### How to read the confidence
The confidence is the model's probability for its answer, from 25% (a pure guess between four answers) to 100%.
Under 60% the app tells you the model is not sure and shows its two best answers: take the photo again, closer,
or check the rules yourself.

### Please keep in mind
- This is a student project (ARI 410/510, University of Michigan-Flint, Fall 2026). It is not an official service of
  the City of Flint or of the University. When the answer matters, follow the City of Flint and Priority Waste curbside rules.
- On {predictor.info['test']['photos']} test photos the model was right {predictor.info['test']['accuracy']:.0%} of the time
  (macro-F1 {predictor.info['test']['macro_f1']:.2f}). It is good at *accepted* and *not accepted*, and weak at
  *accepted after prep* and *cannot determine*: it sees the kind of item better than whether it is clean or empty.
- It was trained on single items photographed up close. When a photo shows several items, the app marks each one
  it recognises and answers for each cut-out separately; it can miss items or mark one item twice. One item per
  photo stays the most reliable way.
- Photos: unless you untick the box under the photo, a small copy and its answer are shown to every visitor under
  "Recently checked" (newest 15, older ones are deleted). With the box unticked the photo is used for the one
  prediction and is not kept.
  Photos that look like a person, a room, an animal or a screen get no answer and are never kept.
- "Looks like ..." comes from a second, general model that only names the item so the app can quote the matching
  rule. It can be wrong; when it disagrees with the answer, the app leaves it out.
- Feedback: the thumbs under an answer save the answer and your vote; for a wrong answer you can pick the right one.
  Unless you untick "Keep my photo with my feedback", the photo is kept too, for the team only, so that it can be
  checked, labeled and added to the training data. Nothing retrains by itself.
"""


def result_card(r):
    """The answer as one block: a big coloured word, why, what to do next, and a button for the next item."""
    colour, dark = SOLID[r["label"]]
    ink = BLUE if dark else "#fff"
    why = ""
    if r["item"]:
        why = f'<div class="bcc-why"><b>Looks like {r["item"]["name"]}.</b> {r["item"]["rule"]}</div>'
    two = ""
    if not r["sure"]:
        sec = r["second"]
        two = (f'<div class="bcc-two"><b>The model is not sure about this photo.</b> Its two best answers:'
               f'<div class="bcc-two-row"><div style="background:{colour};color:{ink}">{r["label_name"]}<small>{r["confidence"]:.0%}</small></div>'
               f'<div style="background:{SOLID[sec["label"]][0]};color:{BLUE if SOLID[sec["label"]][1] else "#fff"}">{sec["label_name"]}'
               f'<small>{sec["confidence"]:.0%}</small></div></div>Take the photo again: closer, one item, plain background.</div>')
    if r.get("conflict"):
        # the two models disagree: neither is trusted over the other, so the visitor is told to treat the answer as uncertain
        two += (f'<div class="bcc-two"><b>Treat this answer as uncertain.</b> The item looks like {r["conflict"]["name"]}, and the rule for that is: '
                f'{r["conflict"]["rule"]} The model\'s own answer is “{r["label_name"]}”. Check the item yourself or take a clearer photo.</div>')
    steps = "".join(f"<li>{t}</li>" for t in NEXT[r["label"]])
    return (f'<div class="bcc-result" style="border-color:{colour}">'
            f'<div class="bcc-big" style="background:{colour};color:{ink}"><div class="bcc-big-icon">{STYLE[r["label"]][0]}</div>'
            f'<div class="bcc-big-word">{r["label_name"]}</div>'
            f'<div class="bcc-big-conf">confidence <b>{r["confidence"]:.0%}</b> · <code>{r["label"]}</code></div></div>'
            f'<div class="bcc-body">{two}{why}<div class="bcc-next-title">What to do</div><ul class="bcc-next">{steps}</ul>{AGAIN}'
            f'<span class="bcc-rules"><a href="{RULES_URL}" target="_blank" rel="noopener">Check the City of Flint recycling rules</a></span>'
            f'<div class="bcc-time">Prediction took {r["seconds"]:.2f} s on this server.</div></div></div>')


def refused_card(message):
    """Shown instead of an answer when the photo is not of one item (a person, a room, an animal, a screen)."""
    return (f'<div class="bcc-result" style="border-color:#5A6678"><div class="bcc-big" style="background:#5A6678;color:#fff">'
            f'<div class="bcc-big-icon">!</div><div class="bcc-big-word">No item found</div></div>'
            f'<div class="bcc-body"><div class="bcc-why">{message}</div>{AGAIN}</div></div>')


# chip colour on a marked item: blue (with the cart) = blue cart, red = not, grey = cannot tell
CHIP = {"accepted": "#2F65A7", "accepted_after_prep": "#2F65A7", "not_accepted": "#C73A3A", "cannot_determine": "#5A6678"}
MINI_CART = CART.replace('width="58" height="58"', "")


def multi_card(photo, items, whole):
    """Several items in one photo: the photo with every item marked and named, and one answer card per item.

    Tapping a mark shows that item's card. This is plain HTML and CSS (hidden radio buttons), so it needs no script.
    `whole` is the answer for the photo as a whole (None when it was refused); it is offered as the last choice.
    """
    img = predictor.open_image(photo)
    img.thumbnail((900, 900))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    src = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    radios, boxes, tabs, details = "", "", "", ""
    for k, it in enumerate(items):
        r, (x0, y0, x1, y1) = it["result"], it["box"]
        shaky = not r["sure"] or bool(r.get("conflict"))          # low confidence, or the item's rule disagrees: shown grey, not blue or red
        colour = CHIP["cannot_determine"] if shaky else CHIP[r["label"]]
        mark = "?" if shaky or r["label"] == "cannot_determine" else (MINI_CART if r["label"] in ("accepted", "accepted_after_prep") else "✕")
        words = r["seen"].split(" ", 1)
        name = (words[1] if words[0] in ("a", "an") and len(words) > 1 else r["seen"]).capitalize()
        radios += f'<input type="radio" name="bccit" id="bccit{k}" class="bcc-pick">'
        boxes += (f'<label for="bccit{k}" class="bcc-box bcc-b{k}" style="left:{x0:.2%};top:{y0:.2%};width:{x1 - x0:.2%};height:{y1 - y0:.2%};'
                  f'--c:{colour};--ink:#fff;--d:{0.15 + 0.18 * k:.2f}s"><span class="bcc-chip{" low" if y0 < 0.07 else ""}"><i>{mark}</i>{name}</span></label>')
        tabs += f'<label for="bccit{k}" class="bcc-t{k}" style="--c:{colour};--ink:#fff">{name}</label>'
        details += f'<div class="bcc-detail bcc-d{k}">{result_card(r)}</div>'
    if whole:
        k = MAX_ITEMS
        radios += f'<input type="radio" name="bccit" id="bccit{k}" class="bcc-pick">'
        tabs += f'<label for="bccit{k}" class="bcc-t{k}" style="--c:#5A6678;--ink:#fff">Whole photo as one item</label>'
        details += f'<div class="bcc-detail bcc-d{k}">{result_card(whole)}</div>'
    firm = [it["result"] for it in items if it["result"]["sure"] and not it["result"].get("conflict")]
    n_in = sum(r["label"] in ("accepted", "accepted_after_prep") for r in firm)
    n_out = sum(r["label"] == "not_accepted" for r in firm)
    n_q = len(items) - n_in - n_out
    counts = f"{n_in} for the blue cart · {n_out} not" + (f" · {n_q} not sure" if n_q else "")
    return (f'<div class="bcc-multi"><div class="bcc-multi-head">{len(items)} items found'
            f'<small>{counts} · tap an item for the details</small></div>'
            f'{radios}<div class="bcc-stage"><img src="{src}" alt="Your photo with the items marked">{boxes}</div>'
            f'<div class="bcc-legend"><span><b style="background:#2F65A7"></b>blue cart (see details for prep)</span>'
            f'<span><b style="background:#C73A3A"></b>not for the blue cart</span><span><b style="background:#5A6678"></b>not sure</span></div>'
            f'<div class="bcc-missed">An item is not marked? The app can miss items. Take a photo of that item alone.</div>'
            f'<div class="bcc-tabs">{tabs}</div><div class="bcc-hint">👆 Tap an item on the photo to see the answer, the reason and the Flint rule.</div>'
            f'{details}<div style="padding:0 12px 12px">{AGAIN}</div></div>')


def plain_result(r):
    """One answer as plain data (for the API and for the thumbs)."""
    return {"label": r["label"], "label_name": r["label_name"], "confidence": round(r["confidence"], 4), "sure": r["sure"],
            "advice": r["advice"], "probabilities": {l: round(p, 4) for l, p in r["probabilities"].items()},
            "decided_by": "item rule (not a kind of item the model was trained on)" if r.get("by_rule") else "model",
            "uncertain_because": (f"looks like {r['conflict']['name']}: {r['conflict']['rule']}" if r.get("conflict") else None),
            "looks_like": r["item"]["name"] if r["item"] else None, "rule": r["item"]["rule"] if r["item"] else None,
            "second_choice": {"label": r["second"]["label"], "confidence": round(r["second"]["confidence"], 4)},
            "seconds": round(r["seconds"], 3), "model": f"{predictor.info['name']} {predictor.info['version']}"}


def classify(photo):
    """One photo -> the answer card, the four probabilities for the chart, and the plain result for API callers.

    When the photo shows two or more recognisable items, the card marks each of them on the photo instead, and the
    plain result has "label": None and a list "items" (one answer per item, with its box as fractions of the photo).
    """
    try:
        items = predictor.find_items(photo)
    except BadInput as e:
        raise gr.Error(str(e), duration=8) from None
    if items:
        try:
            whole = predictor.predict(photo)
        except BadInput:
            whole = None
        listed = [dict(plain_result(it["result"]), seen=it["result"]["seen"], box=[round(v, 4) for v in it["box"]]) for it in items]
        return multi_card(photo, items, whole), None, {"label": None, "several_items": True, "items": listed,
                                                         "whole_photo": plain_result(whole) if whole else None}
    try:
        r = predictor.predict(photo)
    except NotAnItem as e:
        return refused_card(str(e)), None, {"label": None, "refused": True, "message": str(e)}
    except BadInput as e:
        raise gr.Error(str(e), duration=8) from None
    return result_card(r), {LABEL_TEXT[l][0]: p for l, p in r["probabilities"].items()}, plain_result(r)


def recent_items():
    """The saved recent checks, newest first: [{"file", "label", "confidence", "time"}]."""
    try:
        return json.loads((RECENT_DIR / "recent.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def recent_gallery():
    """(image path, caption) pairs for the gallery."""
    short = {"accepted": "✓ Accepted", "accepted_after_prep": "≈ After prep", "not_accepted": "✕ Not accepted", "cannot_determine": "? Unclear"}
    return [(str(RECENT_DIR / r["file"]), f"▦ {r.get('count', 2)} items" if r["label"] == "several" else f"{short[r['label']]} {r['confidence']:.0%}")
            for r in recent_items() if (RECENT_DIR / r["file"]).is_file()]


def remember(photo, share, result):
    """After a check: keep a small copy of the photo in the recent list (when the visitor left the box ticked)."""
    # a photo with several items is kept too (caption "3 items"), unless the photo as a whole was refused (a person in it)
    several = bool(result and result.get("several_items") and result.get("whole_photo"))
    if share and photo and result and (result.get("label") or several):
        try:
            digest = hashlib.sha1(Path(photo).read_bytes()).hexdigest()[:16]
            with RECENT_LOCK:
                items = recent_items()
                if not any(r["file"].startswith(digest) for r in items):       # the same photo checked twice counts once
                    RECENT_DIR.mkdir(parents=True, exist_ok=True)
                    small = predictor.open_image(photo)                         # upright RGB; re-saving drops GPS and other metadata
                    small.thumbnail((480, 480))
                    small.save(RECENT_DIR / f"{digest}.jpg", "JPEG", quality=82)
                    entry = ({"label": "several", "count": len(result["items"]), "confidence": 0.0} if several else
                             {"label": result["label"], "confidence": result["confidence"]})
                    items.insert(0, dict(entry, file=f"{digest}.jpg", time=int(time.time())))
                    for old in items[RECENT_KEEP:]:
                        (RECENT_DIR / old["file"]).unlink(missing_ok=True)
                    (RECENT_DIR / "recent.json").write_text(json.dumps(items[:RECENT_KEEP]), encoding="utf-8")
        except (BadInput, OSError):
            pass                                                                # the recent list is a nicety; never break a check
    return recent_gallery()


def after_check(photo, share, result, tally):
    """Runs after every check from the page: recent list, this visitor's tally, and the feedback buttons for the new answer."""
    gallery = remember(photo, share, result)
    tally = dict(tally or {})
    if result and result.get("label"):
        tally[result["label"]] = tally.get(result["label"], 0) + 1
    n = sum(tally.values())
    parts = " · ".join(f"{tally[l]} {LABEL_TEXT[l][0].lower()}" for l in LABEL_TEXT if tally.get(l))
    text = f'<div class="bcc-tally">You have checked <b>{n}</b> item{"s" if n != 1 else ""} this visit: {parts}</div>' if n else ""
    voted = bool(result and result.get("label"))
    ask = '<div class="bcc-ask">Is this answer right? Your feedback helps the team improve the model.</div>' if voted else ""
    return (gallery, tally, text, gr.update(visible=voted), gr.update(interactive=True), gr.update(interactive=True), ask,
            gr.update(visible=False), gr.update(visible=voted))


def save_feedback(result, right, photo, learn, correct_label=None):
    """One line of feedback in feedback.jsonl: the answer, the vote, and (for a wrong answer) what the visitor says is right.

    When the visitor left the "keep my photo" box ticked, a copy of the photo (at most 1024 px, metadata removed) is
    kept in feedback/photos/, so the team can look at it, give it a proper label and add it to the training data.
    These photos are never shown on the page. A visitor's vote is an opinion, not a label: it is reviewed first.
    """
    if not (result and result.get("label")):
        return
    try:
        folder = FEEDBACK_FILE.parent / "photos"
        name = None
        if learn and photo and Path(photo).is_file():
            name = hashlib.sha1(Path(photo).read_bytes()).hexdigest()[:16] + ".jpg"
            if not (folder / name).is_file():
                folder.mkdir(parents=True, exist_ok=True)
                if sum(1 for _ in folder.iterdir()) < FEEDBACK_PHOTOS_MAX:
                    img = predictor.open_image(photo)
                    img.thumbnail((1024, 1024))
                    img.save(folder / name, "JPEG", quality=88)
                else:
                    name = None
        FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
        with RECENT_LOCK, FEEDBACK_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": int(time.time()), "right": right, "label": result["label"], "confidence": result["confidence"],
                                "looks_like": result.get("looks_like"), "correct_label": correct_label or (result["label"] if right else None),
                                "photo": name}) + chr(10))
    except (BadInput, OSError):
        pass


def vote(result, right, photo, learn):
    """A thumb. Thumbs-up is saved at once; thumbs-down is saved and then asks which answer is the right one."""
    save_feedback(result, right, photo, learn)
    text = ('<div class="bcc-thanks">Thank you, noted.</div>' if right else
            '<div class="bcc-ask">Thanks. Which answer is the right one for this item?</div>')
    return gr.update(interactive=False), gr.update(interactive=False), text, gr.update(visible=not right)


def correct(result, label, photo, learn):
    """The visitor picked the right answer for a photo the model got wrong."""
    save_feedback(result, False, photo, learn, correct_label=label)
    return f'<div class="bcc-thanks">Thank you. Saved: the right answer is “{LABEL_TEXT[label][0]}”.</div>', gr.update(visible=False)


def phone_panel(request: gr.Request):
    """A QR code with the address of this page, so a phone can open it and use its camera."""
    url = os.environ.get("BLUECART_PUBLIC_URL", "").strip()
    if not url:
        h = request.headers
        host = h.get("x-forwarded-host") or h.get("host") or "localhost"
        proto = h.get("x-forwarded-proto") or ("http" if host.split(":")[0] in ("localhost", "127.0.0.1") else "https")
        url = f"{proto}://{host}/"
    local = url.split("//")[-1].split(":")[0].split("/")[0] in ("localhost", "127.0.0.1", "0.0.0.0")
    # the code carries ?scan=1: on a phone the page then opens as one full-screen "tap to open the camera" button
    svg = segno.make(url + "?scan=1&__theme=light", error="m").svg_inline(border=1, dark=BLUE, omitsize=True)
    note = "<i>This copy runs on this computer only; the code works on the public address.</i>" if local else ""
    return header_html(f'<div class="bcc-qr">{svg}<div><span class="bcc-qr-badge">SCAN ME</span>'
                       f'<div class="bcc-qr-title">Check items with your phone</div>'
                       f'<a href="{url}">{url.split("//")[-1].rstrip("/")}</a>{note}'
                       f'<span class="bcc-print-link">🖨 Print as a poster</span></div></div>')


def rescan(evt: gr.SelectData):
    """A tap on a photo in the recent list: put it in the photo box and check it again."""
    items = recent_gallery()
    if evt.index is None or evt.index >= len(items):
        raise gr.Error("That photo is no longer in the list.", duration=5)
    return (items[evt.index][0], *classify(items[evt.index][0]))


def from_camera(file):
    """The phone button: show the new photo in the photo box and check it at once."""
    return (file, *classify(file))


with gr.Blocks(title="Blue Cart Check") as demo:
    header = gr.HTML(header_html())
    with gr.Row(elem_id="bcc-main", equal_height=False):
        with gr.Column(elem_id="bcc-left", scale=5):
            camera = gr.UploadButton("📷 Take a photo of the item", file_types=["image"], elem_id="bcc-camera")
            photo = gr.Image(type="filepath", label="Photo of the item", sources=["upload", "webcam", "clipboard"], height=380, elem_id="bcc-photo")
            with gr.Row():
                clear = gr.ClearButton(value="Clear", elem_id="bcc-clear", scale=1)
                go = gr.Button("Check this item", variant="primary", elem_id="bcc-go", scale=3)
            share = gr.Checkbox(value=True, label=SHARE_TEXT, elem_id="bcc-share")
            with gr.Column(elem_id="bcc-extras"):
                examples_box = gr.Column()
                recent = gr.Gallery(label=f"Recently checked by others (newest {RECENT_KEEP}) · tap a photo to scan it again", columns=5,
                                    height="auto", object_fit="cover", allow_preview=False, interactive=False, elem_id="bcc-recent",
                                    buttons=[], fit_columns=False)
        with gr.Column(elem_id="bcc-right", scale=6):
            answer = gr.HTML(EMPTY, elem_id="bcc-answer")
            with gr.Row(visible=False, elem_id="bcc-vote") as votes:
                up = gr.Button("👍 The answer is right")
                down = gr.Button("👎 It is wrong")
            thanks = gr.HTML()
            with gr.Row(visible=False, elem_id="bcc-fix") as fix:
                fix_buttons = {l: gr.Button(LABEL_TEXT[l][0], elem_id=f"bcc-fix-{l}", min_width=120) for l in LABEL_TEXT}
            learn = gr.Checkbox(value=True, label=LEARN_TEXT, elem_id="bcc-learn", visible=False)
            tally_text = gr.HTML()
            tally = gr.State({})
            probs = gr.Label(num_top_classes=4, label="Confidence for each of the four answers")
            raw = gr.JSON(visible=False)                      # the same result as plain data, for the API
    outputs = [answer, probs, raw]
    with examples_box:
        gr.Examples(EXAMPLES, inputs=photo, outputs=outputs, fn=classify, run_on_click=True, cache_examples=False,
                    label="No photo at hand? Tap an example", elem_id="bcc-examples")
    with gr.Accordion("What the answers mean, and what this app cannot do", open=False):
        gr.Markdown(ABOUT)
    gr.HTML('<div class="bcc-foot">Student project, not an official service of the City of Flint or the University of Michigan. '
            'Curbside rules: City of Flint / Priority Waste.</div>')

    show = "() => { if (window.bccScanDone) window.bccScanDone(); }"
    keep = dict(fn=after_check, inputs=[photo, share, raw, tally], outputs=[recent, tally, tally_text, votes, up, down, thanks, fix, learn], api_name=False)
    quiet = dict(keep, fn=lambda ph, r, t: after_check(ph, False, r, t), inputs=[photo, raw, tally])   # a rescan is not added to the list again
    up.click(lambda r, ph, k: vote(r, True, ph, k), inputs=[raw, photo, learn], outputs=[up, down, thanks, fix], api_name=False)
    down.click(lambda r, ph, k: vote(r, False, ph, k), inputs=[raw, photo, learn], outputs=[up, down, thanks, fix], api_name=False)
    for _label, _button in fix_buttons.items():
        _button.click(lambda r, ph, k, _l=_label: correct(r, _l, ph, k), inputs=[raw, photo, learn], outputs=[thanks, fix], api_name=False)
    go.click(classify, inputs=photo, outputs=outputs, api_name="predict").then(None, js=show).success(**keep)
    # a new photo is checked at once, and on a phone the page moves to the answer
    photo.upload(classify, inputs=photo, outputs=outputs, api_name=False).then(None, js=show).success(**keep)
    camera.upload(from_camera, inputs=camera, outputs=[photo] + outputs, api_name=False).then(None, js=show).success(**keep)
    recent.select(rescan, outputs=[photo] + outputs, api_name=False).then(None, js=show).success(**quiet)
    clear.add([photo, probs, raw])
    clear.click(lambda: (EMPTY, gr.update(visible=False), "", gr.update(visible=False), gr.update(visible=False)),
                outputs=[answer, votes, thanks, fix, learn], api_name=False)
    demo.load(phone_panel, outputs=header, api_name=False)
    demo.load(recent_gallery, outputs=recent, api_name=False)
    gr.Timer(30).tick(recent_gallery, outputs=recent, api_name=False)          # other visitors' new checks show up without a reload

if __name__ == "__main__":
    theme = gr.themes.Soft(primary_hue="blue", neutral_hue="slate", font=["Inter", "system-ui", "Segoe UI", "Arial", "sans-serif"])
    demo.queue(max_size=20).launch(server_name=os.environ.get("HOST", "0.0.0.0"), server_port=int(os.environ.get("PORT", "7860")),
                                   show_error=True, theme=theme, css=CSS, js=ON_LOAD.replace('POSTER_FN', PRINT_POSTER), allowed_paths=[str(RECENT_DIR)],
                                   pwa=True, favicon_path=str(HERE / "static" / "icon.png"))
