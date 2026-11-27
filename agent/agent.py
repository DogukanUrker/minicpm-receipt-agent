"""receipt agent: MiniCPM-V 4.7 (brain) + MiniCPM-OCR 1.0 (eyes) + MiniCPM-OCR Jev (self-check).

the brain sees the photo, decides which regions to read, reads them through the ocr tool
(every read comes back with a jev confidence), checks the arithmetic, re-reads what doesn't add up,
and submits a ledger entry with the fields it could not verify flagged for human review.
everything runs locally on one rtx 3060.
"""
import json, os, re, time
import httpx
from PIL import Image
from clients import V47, ocr, jev, data_url, brain_view

LOW = 0.5          # jev score below this -> try sampled candidates (official tts recipe)
N_SAMPLES = 3      # extra sampled candidates per low-confidence read
NOJEV = os.environ.get("AGENT_NOJEV") == "1"   # ablation: no jev, no confidence, no resampling
MAX_TURNS = 14

SYSTEM = """You are a bookkeeping agent. You turn a photo of a receipt into a verified ledger entry.

You can see the photo, but your own reading of small print is not reliable. Use the tools:
- read_region(box): a dedicated OCR model reads that part of the photo. box = [x1, y1, x2, y2] in 0-1000 coordinates of the photo. Every result has a confidence from an independent checker (0-1). Use [0,0,1000,1000] to read everything.
- calc(expression): exact arithmetic, e.g. "17500+46000+27500".
- submit(entry): your final answer. Call it exactly once.

How to work:
1. Read the whole receipt first. A whole-photo read often gets low confidence just because of background or blurred parts. Use it as a map, then read the parts that matter (items, totals) with tighter boxes.
2. Work out the line items and the totals block. If a read has low confidence, read a tighter box around just that part.
   Skip shop names, addresses, dates and blurred areas: they are not part of the entry, and the OCR model may hallucinate on blur.
3. Check the math with calc: item prices (price is the line amount, after quantity) should add up to the subtotal or total, and subtotal + tax + service - discount should match the total. Some receipts print tax that is already included in the prices, or a discount that a voucher covers, so not every line has to add up. If something does not add up, re-read the regions involved once or twice, then decide and flag what is still unclear.
4. Submit. Fill every field: use "" when the receipt does not have it (no tax line -> tax ""). Copy numbers exactly as printed (keep separators like "60.000" or "91,000"). price is the line amount.
5. `review` is for a human checker. Add a field only when its value may be wrong: a key read stayed low confidence AND the math does not confirm it, or two reads disagree. Do not list fields that are absent from the receipt, and do not list fields the math confirms. Blurred shop names, addresses and dates do not matter here. An empty review list is the normal case for a clear receipt.
"""

TOOLS = [
    {"type": "function", "function": {
        "name": "read_region",
        "description": "OCR a region of the receipt photo with MiniCPM-OCR. Returns text and a 0-1 confidence from MiniCPM-OCR Jev.",
        "parameters": {"type": "object", "properties": {
            "box": {"type": "array", "items": {"type": "integer"}, "description": "[x1, y1, x2, y2] in 0-1000 coordinates"}},
            "required": ["box"]}}},
    {"type": "function", "function": {
        "name": "calc",
        "description": "Evaluate an arithmetic expression exactly. Only numbers and + - * / ( ).",
        "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}},
    {"type": "function", "function": {
        "name": "submit",
        "description": "Submit the final ledger entry. Call once.",
        "parameters": {"type": "object", "properties": {
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string"}, "qty": {"type": "string"}, "price": {"type": "string"}}}},
            "subtotal": {"type": "string"}, "tax": {"type": "string"}, "service": {"type": "string"},
            "discount": {"type": "string"}, "total": {"type": "string"},
            "review": {"type": "array", "items": {"type": "object", "properties": {
                "field": {"type": "string", "enum": ["items", "subtotal", "tax", "service", "discount", "total"]},
                "reason": {"type": "string"}}}}},
            "required": ["items", "subtotal", "tax", "service", "discount", "total", "review"]}}},
]


def _ink(gray, x1, y1, x2, y2):
    """dark-pixel mask: pixels clearly darker than their neighbourhood (works on shadowed photos)."""
    from PIL import ImageFilter, ImageChops
    reg = gray.crop((x1, y1, x2, y2))
    bg = reg.filter(ImageFilter.MedianFilter(15))
    return ImageChops.subtract(bg, reg).point(lambda v: 255 if v > 40 else 0)


def _snap(gray, px, max_frac=0.08):
    """move box edges outward into blank space so no text line or word is cut in half.
    vertical: stop at the first blank row. horizontal: stop at a blank strip wider than a letter gap."""
    import numpy as np
    W, H = gray.size
    x1, y1, x2, y2 = [int(v) for v in px]
    my, mx = int(max_frac * H), int(2 * max_frac * W)
    X1, Y1, X2, Y2 = max(0, x1 - mx), max(0, y1 - my), min(W, x2 + mx), min(H, y2 + my)
    a = np.asarray(_ink(gray, X1, Y1, X2, Y2)) > 0
    x1, x2, y1, y2 = x1 - X1, x2 - X1, y1 - Y1, y2 - Y1
    rows = a[:, x1:x2].sum(1)
    rthr = max(1, 0.003 * (x2 - x1))
    while y1 > 0 and rows[y1] > rthr: y1 -= 1
    while y2 < len(rows) - 1 and rows[y2 - 1] > rthr: y2 += 1
    cols = a[y1:y2, :].sum(0) > 0
    gap = max(6, int(0.03 * W))
    while x1 > 0 and cols[max(0, x1 - gap):x1].any(): x1 -= 1
    while x2 < len(cols) and cols[x2:x2 + gap].any(): x2 += 1
    return x1 + X1, y1 + Y1, x2 + X1, y2 + Y1


def crop_box(img: Image.Image, box, margin=0.01):
    x1, y1, x2, y2 = [max(0, min(1000, int(v))) for v in box]
    if x2 < x1: x1, x2 = x2, x1
    if y2 < y1: y1, y2 = y2, y1
    W, H = img.size
    px = (x1 * W / 1000, y1 * H / 1000, x2 * W / 1000, y2 * H / 1000)
    if px[2] - px[0] < 12 or px[3] - px[1] < 12:
        return None, px
    if (x2 - x1) * (y2 - y1) < 900_000:   # not a whole-photo read: snap edges into whitespace
        px = _snap(img.convert("L"), px)
    mx, my = margin * W, margin * H
    px = (max(0, px[0] - mx), max(0, px[1] - my), min(W, px[2] + mx), min(H, px[3] + my))
    return img.crop(tuple(int(v) for v in px)), px


def safe_jev(crop, text):
    """jev can refuse (context) or the server can hiccup: treat as unscored = 0, never crash the run."""
    for attempt in range(3):
        try:
            return jev(crop, text)
        except Exception as e:
            err = str(e)
            if "400" in err:
                return 0.0
            time.sleep(10)
    return 0.0


def read_region(img, box, log):
    crop, px = crop_box(img, box)
    if crop is None:
        return {"error": "box too small"}
    text, dt = ocr(crop)
    if NOJEV:
        log.append({"tool": "read_region", "box": box, "px": px, "candidates": [{"text": text, "score": -1, "how": "greedy"}],
                    "chosen": {"text": text, "score": -1, "how": "greedy"}})
        return {"text": text}
    score = safe_jev(crop, text)
    cands = [{"text": text, "score": score, "how": "greedy"}]
    if score < LOW:  # official tts recipe: sample candidates, keep the one jev likes best
        for _ in range(N_SAMPLES):
            t2, _ = ocr(crop, sample=True)
            if any(c["text"] == t2 for c in cands):
                continue
            cands.append({"text": t2, "score": safe_jev(crop, t2), "how": "sampled"})
    best = max(cands, key=lambda c: c["score"])
    log.append({"tool": "read_region", "box": box, "px": px, "candidates": cands, "chosen": best})
    return {"text": best["text"], "confidence": round(best["score"], 3),
            "note": "low confidence, consider a tighter box" if best["score"] < LOW else "ok"}


def calc(expr, log):
    clean = expr.replace(",", "")
    if not re.fullmatch(r"[\d\s\.\+\-\*/\(\)]+", clean):
        out = {"error": "only numbers and + - * / ( ) allowed"}
    else:
        try:
            v = eval(clean, {"__builtins__": {}}, {})
            out = {"result": round(v, 4)}
        except Exception as e:
            out = {"error": str(e)}
    log.append({"tool": "calc", "expression": expr, **out})
    return out


def system_prompt():
    if not NOJEV:
        return SYSTEM
    p = SYSTEM.replace(" Every result has a confidence from an independent checker (0-1).", "")
    p = p.replace(" A whole-photo read often gets low confidence just because of background or blurred parts.", "")
    p = p.replace("If a read has low confidence, read a tighter box around just that part.", "If a read looks wrong, read a tighter box around just that part.")
    p = p.replace("a key read stayed low confidence AND the math does not confirm it", "a key read looks unreliable AND the math does not confirm it")
    return p


def tools_list():
    if not NOJEV:
        return TOOLS
    t = json.loads(json.dumps(TOOLS))
    t[0]["function"]["description"] = "OCR a region of the receipt photo with MiniCPM-OCR. Returns text."
    return t


def chat(messages, tools=TOOLS, max_tokens=8192):
    body = {"model": "minicpm-v47", "messages": messages, "max_tokens": max_tokens}
    if tools: body["tools"] = tools
    r = httpx.post(f"{V47}/v1/chat/completions", json=body, timeout=1800).json()
    if "choices" not in r:
        raise RuntimeError(json.dumps(r)[:500])
    return r["choices"][0]["message"], r.get("timings", {})


def run(image_path: str):
    img = Image.open(image_path).convert("RGB")
    log, trace = [], []
    messages = [{"role": "system", "content": system_prompt()},
                {"role": "user", "content": [{"type": "image_url", "image_url": {"url": data_url(brain_view(img))}},
                                             {"type": "text", "text": "Make the ledger entry for this receipt."}]}]
    entry, t0 = None, time.time()
    for turn in range(MAX_TURNS):
        last = turn >= MAX_TURNS - 2
        if last:  # out of budget: submit what you have, flag what is unverified
            messages.append({"role": "user", "content": "Time is up. Call submit now with your best values, and put anything unverified in review."})
        msg, tm = chat(messages, tools=[tools_list()[2]] if last else tools_list())
        trace.append({"turn": turn, "thinking": msg.get("reasoning_content", ""), "content": msg.get("content", ""),
                      "tool_calls": msg.get("tool_calls", []), "timings": tm})
        calls = msg.get("tool_calls") or []
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls} if calls
                        else {"role": "assistant", "content": msg.get("content") or ""})
        if not calls:
            messages.append({"role": "user", "content": "Use the tools. Finish by calling submit."})
            continue
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            if name == "read_region":
                out = read_region(img, args.get("box", [0, 0, 1000, 1000]), log)
            elif name == "calc":
                out = calc(str(args.get("expression", "")), log)
            elif name == "submit":
                entry = args; out = {"ok": True}
                log.append({"tool": "submit", "entry": args})
            else:
                out = {"error": f"unknown tool {name}"}
            messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": json.dumps(out, ensure_ascii=False)})
        if entry is not None:
            break
    return {"image": image_path, "entry": entry, "tools": log, "trace": trace, "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    import sys
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False, indent=1)[:6000])
