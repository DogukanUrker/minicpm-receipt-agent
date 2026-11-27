"""download and prepare the test sets. usage: python prepare_data.py [cord] [cordhard] [sroie]  (default: cord cordhard)

cord      CORD-v2 test split, 100 receipt photos (naver-clova-ix/cord-v2, CC-BY-4.0)
cordhard  the same photos made hard: longest side 700 px, gaussian blur 0.8, jpeg quality 30
sroie     first 100 receipts of the SROIE test split, totals only (podbilabs/sroie-donut mirror of ICDAR 2019 SROIE)
"""
import io, json, os, sys, urllib.request
from pathlib import Path
from PIL import Image, ImageFilter

DATA = Path(__file__).resolve().parent / "data"
HF = "https://huggingface.co/datasets"


def fetch(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, path)
    return path


def cord():
    import pyarrow.parquet as pq
    d = DATA / "cord"; (d / "img").mkdir(parents=True, exist_ok=True)
    pq_path = fetch(f"{HF}/naver-clova-ix/cord-v2/resolve/main/data/test-00000-of-00001-9c204eb3f4e11791.parquet", d / "test.parquet")
    with open(d / "gt.jsonl", "w") as out:
        for i, r in enumerate(pq.read_table(pq_path).to_pylist()):
            gt = json.loads(r["ground_truth"])
            ext = os.path.splitext(r["image"]["path"] or "x.png")[1] or ".png"
            fn = f"img/cord_{i:03d}{ext}"
            (d / fn).write_bytes(r["image"]["bytes"])
            out.write(json.dumps({"id": f"cord_{i:03d}", "image": fn, "gt_parse": gt["gt_parse"],
                                  "valid_line": gt.get("valid_line", []), "meta": gt.get("meta", {})}) + "\n")


def cordhard():
    if not (DATA / "cord/gt.jsonl").exists():
        cord()
    d = DATA / "cordhard"; (d / "img").mkdir(parents=True, exist_ok=True)
    with open(d / "gt.jsonl", "w") as out:
        for l in open(DATA / "cord/gt.jsonl"):
            r = json.loads(l)
            im = Image.open(DATA / "cord" / r["image"]).convert("RGB")
            w, h = im.size
            f = min(1.0, 700 / max(w, h))   # phone-thumbnail resolution
            im = im.resize((max(1, int(w * f)), max(1, int(h * f))), Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.8))
            b = io.BytesIO(); im.save(b, "JPEG", quality=30); im = Image.open(b).convert("RGB")
            i = r["id"].replace("cord_", "cordhard_")
            im.save(d / f"img/{i}.png")
            r["id"] = i; r["image"] = f"img/{i}.png"
            out.write(json.dumps(r) + "\n")


def sroie():
    d = DATA / "sroie"; (d / "img").mkdir(parents=True, exist_ok=True)
    meta = fetch(f"{HF}/podbilabs/sroie-donut/resolve/main/test/metadata.jsonl", d / "metadata.jsonl")
    with open(d / "gt.jsonl", "w") as out:
        for r in [json.loads(l) for l in open(meta)][:100]:
            g = json.loads(r["ground_truth"])["gt_parse"]
            fetch(f"{HF}/podbilabs/sroie-donut/resolve/main/test/{r['file_name']}", d / "img" / r["file_name"])
            out.write(json.dumps({"id": "sroie_" + r["file_name"].rsplit(".", 1)[0], "image": "img/" + r["file_name"],
                                  "gt_parse": {"total": {"total_price": g["total"]}, "menu": []}, "sroie": g}) + "\n")


if __name__ == "__main__":
    for name in sys.argv[1:] or ["cord", "cordhard"]:
        {"cord": cord, "cordhard": cordhard, "sroie": sroie}[name]()
        print(name, "ok")
