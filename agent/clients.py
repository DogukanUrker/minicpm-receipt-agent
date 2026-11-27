"""thin clients for the three local minicpm servers + a jev renderer."""
import base64, io, json, re, time
import httpx
from PIL import Image

OCR = "http://127.0.0.1:18610"
JEV = "http://127.0.0.1:18611"
V47 = "http://127.0.0.1:18612"


def b64png(img: Image.Image) -> str:
    buf = io.BytesIO(); img.save(buf, "PNG"); return base64.b64encode(buf.getvalue()).decode()


def data_url(img: Image.Image) -> str:
    return "data:image/png;base64," + b64png(img)


def brain_view(img: Image.Image, longest=1600) -> Image.Image:
    """what MiniCPM-V 4.7 sees (all modes): long side capped. the ocr tool always reads the full-res photo."""
    f = longest / max(img.size)
    return img if f >= 1 else img.resize((int(img.width * f), int(img.height * f)), Image.LANCZOS)


def ocr(img: Image.Image, prompt="Text Recognition:", sample=False, max_tokens=4096, timeout=300):
    """minicpm-ocr 1.0. greedy = official sdk decode (temp .01, top_p .001, top_k 1); sample = official tts sampling."""
    samp = dict(temperature=0.7, top_p=0.8, top_k=20) if sample else dict(temperature=0.01, top_p=0.001, top_k=1)
    body = {"model": "minicpm-ocr", "max_tokens": max_tokens, "repeat_penalty": 1.0, **samp,
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": data_url(img)}},
                {"type": "text", "text": prompt}]}]}
    t = time.time()
    r = httpx.post(f"{OCR}/v1/chat/completions", json=body, timeout=timeout).json()
    return r["choices"][0]["message"]["content"], time.time() - t


# ---- jev: render the candidate the way the official renderer does (same css, width = crop width) ----
# css and render rules follow the official renderer in github.com/OpenBMB/MiniCPM-OCR (Apache-2.0)
import markdown as md
_CSS = """body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans CJK SC", "Source Han Sans SC",
 "WenQuanYi Micro Hei", "Microsoft YaHei", SimSun, sans-serif; padding: 0; margin: 0; background: #fff; font-size: 18px; line-height: 2.0; }
p { margin: 0.2em 0; }
table { border-collapse: collapse; margin: 0; width: 100%; max-width: 100%; table-layout: fixed; }
th, td { border: 1px solid #999; box-sizing: border-box; padding: 12px; word-break: break-word; overflow-wrap: anywhere; text-align: left; vertical-align: middle; }
th { background-color: #f2f2f2; }"""

_pw = None; _browser = None


def _to_html(text: str) -> str:
    # mirrors the official prepare_render_content for plain text / tables (no math on receipts)
    if re.search(r"<(?:table|div|p|h[1-6]|ul|ol|tr|td|th)\b", text, re.I):
        html = text.replace("\n", "<br>")
        html = re.sub(r"(</?(?:table|thead|tbody|tfoot|tr|th|td)[^>]*>)\s*(?:<br>)+\s*", r"\1", html, flags=re.I)
        return re.sub(r"(?:<br>)+\s*(</?(?:table|thead|tbody|tfoot|tr|th|td)[^>]*>)", r"\1", html, flags=re.I)
    text = re.sub(r"(?m)^(\s*\d+)\.\s", r"\1\\. ", text)
    text = re.sub(r"_{3,}", lambda m: "\\_" * len(m.group()), text)
    return md.markdown(text, extensions=["tables", "fenced_code", "nl2br"])


def _page_html(text: str, width: int) -> str:
    return (f'<!DOCTYPE html><html><head><meta charset="UTF-8"><style>{_CSS}</style></head><body>'
            f'<div id="capture-area" style="width:{width}px;word-break:break-word;overflow-wrap:anywhere">{_to_html(text)}</div></body></html>')


def _trim(img: Image.Image, pad=8) -> Image.Image:
    from PIL import ImageChops
    bbox = ImageChops.difference(img, Image.new("RGB", img.size, (255, 255, 255))).getbbox()
    if not bbox:
        return img
    x1, y1, x2, y2 = bbox
    return img.crop((max(0, x1 - pad), max(0, y1 - pad), min(img.width, x2 + pad), min(img.height, y2 + pad)))


def render(text: str, width: int) -> Image.Image:
    """text blocks: width clamped to 480-1200 like the official layout script; tables: crop width."""
    global _pw, _browser
    from playwright.sync_api import sync_playwright
    if _browser is None:
        _pw = sync_playwright().start(); _browser = _pw.chromium.launch()
    is_table = bool(re.search(r"<(?:table|tr|td|th)\b", text, re.I))
    w = max(64, width) if is_table else min(1200, max(480, width))
    page = _browser.new_page(viewport={"width": w + 400, "height": 200}, device_scale_factor=1)
    try:
        page.set_content(_page_html(text, w), wait_until="domcontentloaded")
        png = page.query_selector("#capture-area").screenshot(type="png")
    finally:
        page.close()
    return _trim(Image.open(io.BytesIO(png)).convert("RGB"))


def jev(crop: Image.Image, text: str, timeout=120) -> float:
    """MiniCPM-OCR Jev: P(candidate text matches the crop). body shape from the official llama.cpp adapter."""
    if crop.width * crop.height > 1_100_000:  # whole photos: cap pixels so jev's vision encoder fits next to the other models
        f = (1_100_000 / (crop.width * crop.height)) ** 0.5
        crop = crop.resize((int(crop.width * f), int(crop.height * f)), Image.LANCZOS)
    rend = render(text, crop.width)
    body = {"state": text, "files": [data_url(crop), data_url(rend)],
            "questions": {"consistency": {"type": "choice", "criteria": {"0": None, "1": None}}}}
    r = httpx.post(f"{JEV}/v1/systemone", json=body, timeout=timeout)
    r.raise_for_status()
    return float(r.json()["answers"]["consistency"]["probabilities"]["1"])
