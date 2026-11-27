"""render one agent run as a 1600x1600 card: photo with every read box (colored by jev score) + the step log.
usage: viz.py <runs/cord_agent.jsonl> <id> <out.png> [--upto N]  (--upto renders the first N steps, for video frames)"""
import base64, html, io, json, sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def color(s):
    return "#2f9e44" if s >= 0.8 else "#f08c00" if s >= 0.5 else "#e03131"


def card(rec, upto=None):
    ds = rec["id"].split("_")[0]
    img_path = next((ROOT / f"data/{ds}/img").glob(rec["id"].split("_", 1)[1] + ".*")) if ds == "sroie" else ROOT / f"data/{ds}/img" / f"{rec["id"]}.png"
    im = Image.open(img_path).convert("RGB")
    W, H = im.size
    scale = min(700 / W, 1180 / H)
    dw, dh = int(W * scale), int(H * scale)
    buf = io.BytesIO(); im.resize((dw, dh)).save(buf, "JPEG", quality=88)
    src = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

    steps = [t for t in rec["tools"]]
    if upto is not None:
        steps = steps[:upto]
    boxes, rows, n = [], [], 0
    for t in steps:
        if t["tool"] == "read_region":
            n += 1
            s = t["chosen"]["score"]; x1, y1, x2, y2 = t["px"]
            whole = (x2 - x1) * (y2 - y1) > 0.8 * W * H
            if not whole:
                boxes.append(f'<div class="box" style="left:{x1*scale}px;top:{y1*scale}px;width:{(x2-x1)*scale}px;'
                             f'height:{(y2-y1)*scale}px;border-color:{color(s)}"><span style="background:{color(s)}">{n}</span></div>')
            txt = html.escape(t["chosen"]["text"].replace("\n", " · "))[:90]
            extra = f' <span class="dim">best of {len(t["candidates"])}</span>' if len(t["candidates"]) > 1 else ""
            rows.append(f'<div class="row"><span class="n" style="background:{color(s)}">{n}</span>'
                        f'<span class="what">{"read whole photo" if whole else "read"}</span>'
                        f'<span class="txt">{txt}</span><span class="sc" style="color:{color(s)}">{s:.2f}</span>{extra}</div>')
        elif t["tool"] == "calc":
            rows.append(f'<div class="row calc"><span class="n calcn">=</span><span class="what">calc</span>'
                        f'<span class="txt">{html.escape(t["expression"])} = <b>{t.get("result", t.get("error"))}</b></span></div>')
        elif t["tool"] == "submit":
            e = t["entry"]
            items = "".join(f'<div class="it"><span>{html.escape(str(i.get("name","")))}</span><span>{html.escape(str(i.get("price","")))}</span></div>'
                            for i in e.get("items", []))
            money = "".join(f'<div class="it"><span>{k}</span><span>{html.escape(str(e[k]))}</span></div>'
                            for k in ("subtotal", "tax", "service", "discount", "total") if e.get(k))
            rev = e.get("review") or []
            revh = ("".join(f'<div class="rev">⚑ {html.escape(r.get("field",""))}: {html.escape(r.get("reason",""))[:110]}</div>' for r in rev)
                    if rev else '<div class="ok">✓ verified, no human review needed</div>')
            rows.append(f'<div class="entry"><div class="eh">ledger entry</div>{items}<div class="sep"></div>{money}{revh}</div>')
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0}} body{{width:1600px;height:1600px;background:#fff;font-family:Inter,"Noto Sans",sans-serif;color:#111}}
.top{{padding:56px 64px 0}} h1{{font-size:54px;font-weight:800;letter-spacing:-1.5px}} .sub{{font-size:24px;color:#868e96;margin-top:10px}}
.wrap{{display:flex;gap:40px;padding:36px 64px}} .photo{{position:relative;width:{dw}px;height:{dh}px;flex:none;border-radius:10px;overflow:hidden}}
.photo img{{display:block}} .box{{position:absolute;border:4px solid;border-radius:4px}}
.box span{{position:absolute;left:-4px;top:-30px;color:#fff;font-size:18px;font-weight:700;padding:2px 8px;border-radius:4px}}
.log{{flex:1;display:flex;flex-direction:column;gap:10px;font-size:21px;min-width:0}}
.row{{display:flex;align-items:center;gap:10px}} .n{{flex:none;width:34px;height:34px;border-radius:50%;color:#fff;font-weight:700;display:flex;align-items:center;justify-content:center;font-size:17px}}
.calcn{{background:#495057}} .what{{flex:none;color:#868e96;width:150px}} .txt{{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-family:"JetBrains Mono",monospace;font-size:19px}}
.sc{{flex:none;font-weight:800;font-variant-numeric:tabular-nums}} .dim{{color:#adb5bd;font-size:16px;flex:none}}
.entry{{margin-top:14px;border:2px solid #111;border-radius:12px;padding:18px 22px}} .eh{{font-weight:800;font-size:22px;margin-bottom:8px;text-transform:uppercase;letter-spacing:1.5px}}
.it{{display:flex;justify-content:space-between;font-family:"JetBrains Mono",monospace;font-size:20px;padding:2px 0}} .sep{{border-top:1px dashed #adb5bd;margin:8px 0}}
.rev{{color:#e03131;font-size:19px;margin-top:8px}} .ok{{color:#2f9e44;font-size:20px;margin-top:10px;font-weight:700}}
.foot{{position:absolute;left:64px;right:64px;bottom:40px;font-size:20px;color:#868e96}}
.legend span{{display:inline-block;width:14px;height:14px;border-radius:3px;margin:0 6px 0 18px;vertical-align:-1px}}
</style></head><body>
<div class="top"><h1>a receipt agent that checks its own reading</h1>
<div class="sub">MiniCPM-V 4.7 plans · MiniCPM-OCR 1.0 reads · MiniCPM-OCR Jev scores every read · all local on one RTX 3060</div></div>
<div class="wrap"><div class="photo"><img src="{src}" width="{dw}" height="{dh}">{''.join(boxes)}</div><div class="log">{''.join(rows)}</div></div>
<div class="foot"><span class="legend">jev score <span style="background:#2f9e44"></span>≥ 0.8 <span style="background:#f08c00"></span>0.5-0.8 <span style="background:#e03131"></span>&lt; 0.5</span> · CORD-v2 {rec['id']} · {rec.get('seconds', '')}s</div>
</body></html>"""


def shoot(html_text, out):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1600, "height": 1600}, device_scale_factor=1)
        pg.set_content(html_text); pg.wait_for_timeout(200); pg.screenshot(path=out); b.close()


if __name__ == "__main__":
    runs, rid, out = sys.argv[1], sys.argv[2], sys.argv[3]
    upto = int(sys.argv[5]) if len(sys.argv) > 5 and sys.argv[4] == "--upto" else None
    rec = next(json.loads(l) for l in open(runs) if json.loads(l)["id"] == rid)
    shoot(card(rec, upto), out)
