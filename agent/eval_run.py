"""run one mode over a test set (DS=cord|cordhard|sroie, 100 receipts each). resumable jsonl.
usage: [DS=cord] eval_run.py <mode> [limit]

modes:
  v47      MiniCPM-V 4.7 alone: photo -> json, one shot
  ocr_v47  MiniCPM-OCR full-photo read -> MiniCPM-V 4.7 (photo + ocr text) -> json, one shot
  agent    the full tool loop (agent.py)
  agent_nojev  the same loop without Jev scores (run with AGENT_NOJEV=1)
"""
import json, re, sys, time, traceback
from pathlib import Path
from PIL import Image
import agent
from clients import ocr, data_url, brain_view

ROOT = Path(__file__).resolve().parent.parent
import os
DS = os.environ.get("DS", "cord")   # cord | sroie
SCHEMA = ('Return only JSON: {"items": [{"name": str, "qty": str, "price": str}], "subtotal": str, "tax": str, '
          '"service": str, "discount": str, "total": str}. price = line amount as printed. Copy numbers exactly as printed. '
          'Use "" for fields that are not on the receipt.')


def parse_json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def one_shot(img, ocr_text=None):
    content = [{"type": "image_url", "image_url": {"url": data_url(brain_view(img))}}]
    prompt = "Make a ledger entry for this receipt. " + SCHEMA
    if ocr_text is not None:
        prompt = f"OCR of the receipt:\n{ocr_text}\n\n" + prompt
    content.append({"type": "text", "text": prompt})
    msg, tm = agent.chat([{"role": "user", "content": content}], tools=None)
    # the thinking gguf sometimes writes the final json inside the reasoning trace: accept it there too
    return parse_json(msg.get("content")) or parse_json(msg.get("reasoning_content")), msg


def main(mode, limit=None):
    rows = [json.loads(l) for l in open(ROOT / f"data/{DS}/gt.jsonl")][: limit or None]
    out_path = ROOT / f"runs/{DS}_{mode}.jsonl"
    done = {json.loads(l)["id"] for l in open(out_path)} if out_path.exists() else set()
    with open(out_path, "a") as out:
        for r in rows:
            if r["id"] in done:
                continue
            path = str(ROOT / f"data/{DS}" / r["image"])
            t0 = time.time()
            rec = {"id": r["id"], "mode": mode}
            try:
                img = Image.open(path).convert("RGB")
                if mode == "v47":
                    rec["entry"], msg = one_shot(img)
                    rec["thinking"] = msg.get("reasoning_content", "")
                elif mode == "ocr_v47":
                    text, _ = ocr(img)
                    rec["ocr"] = text
                    rec["entry"], msg = one_shot(img, text)
                    rec["thinking"] = msg.get("reasoning_content", "")
                elif mode in ("agent", "agent_nojev"):
                    res = agent.run(path)
                    rec.update(entry=res["entry"], tools=res["tools"], trace=res["trace"])
            except Exception:
                rec["error"] = traceback.format_exc()[-800:]
            rec["seconds"] = round(time.time() - t0, 1)
            out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
            print(mode, r["id"], rec["seconds"], "ERR" if "error" in rec else "", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None)
