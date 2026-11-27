"""score runs/<DS>_<mode>.jsonl against the ground truth in data/<DS>/gt.jsonl. usage: [DS=cord|cordhard|sroie] score.py <mode> [<mode> ...]"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MONEY = ("item", "subtotal", "tax", "service", "discount", "total", "price", "menu")


def digits(s):
    return re.sub(r"\D", "", str(s or ""))


def name_key(s):
    return re.sub(r"[^0-9a-z]", "", str(s or "").lower())


def as_list(x):
    return x if isinstance(x, list) else ([x] if isinstance(x, dict) else [])


def gt_fields(g):
    sub, tot = g.get("sub_total") or {}, g.get("total") or {}
    if isinstance(sub, list): sub = sub[0] if sub else {}
    if isinstance(tot, list): tot = tot[0] if tot else {}
    items = [(name_key(m.get("nm")), digits(m.get("price"))) for m in as_list(g.get("menu")) if m.get("nm") or m.get("price")]
    return {"total": digits(tot.get("total_price")), "subtotal": digits(sub.get("subtotal_price")),
            "tax": digits(sub.get("tax_price")), "items": items}


def f1(pred, gold):
    pred, gold = list(pred), list(gold)
    if not pred and not gold: return 1.0
    hit, left = 0, list(gold)
    for p in pred:
        if p in left: hit += 1; left.remove(p)
    if hit == 0: return 0.0
    pr, rc = hit / len(pred), hit / len(gold)
    return 2 * pr * rc / (pr + rc)


def money_flagged(entry):
    """did the agent route this receipt to human review for a money field?"""
    for r in (entry or {}).get("review") or []:
        f = (r.get("field", "") + " " + r.get("reason", "")).lower() if isinstance(r, dict) else str(r).lower()
        if any(k in f for k in MONEY):
            return True
    return False


def score(mode, ds="cord"):
    gts = {json.loads(l)["id"]: gt_fields(json.loads(l)["gt_parse"]) for l in open(ROOT / f"data/{ds}/gt.jsonl")}
    rows = [json.loads(l) for l in open(ROOT / f"runs/{ds}_{mode}.jsonl")]
    res = []
    for r in rows:
        g, e = gts[r["id"]], r.get("entry") or {}
        items = [(name_key(i.get("name")), digits(i.get("price"))) for i in as_list(e.get("items")) if isinstance(i, dict)]
        res.append({
            "id": r["id"],
            "total_ok": bool(g["total"]) and digits(e.get("total")) == g["total"],
            "has_total": bool(g["total"]),
            "subtotal_ok": digits(e.get("subtotal")) == g["subtotal"] if g["subtotal"] else None,
            "tax_ok": digits(e.get("tax")) == g["tax"] if g["tax"] else None,
            "item_f1": f1(items, g["items"]),
            "price_f1": f1([p for _, p in items], [p for _, p in g["items"]]),
            "flagged": money_flagged(e),
            "failed": not r.get("entry"),
            "seconds": r.get("seconds", 0),
        })
    return res


def summary(res):
    n = len(res)
    tot = [r for r in res if r["has_total"]]
    sub = [r for r in res if r["subtotal_ok"] is not None]
    tax = [r for r in res if r["tax_ok"] is not None]
    fl = [r for r in tot if r["flagged"]]
    auto = [r for r in tot if not r["flagged"]]
    pct = lambda xs, k: round(100 * sum(1 for x in xs if x[k]) / len(xs), 1) if xs else None
    return {
        "n": n, "failed": sum(r["failed"] for r in res),
        "total_acc": pct(tot, "total_ok"), "subtotal_acc": pct(sub, "subtotal_ok"), "tax_acc": pct(tax, "tax_ok"),
        "item_f1": round(100 * sum(r["item_f1"] for r in res) / n, 1),
        "price_f1": round(100 * sum(r["price_f1"] for r in res) / n, 1),
        "exact_receipt": round(100 * sum(1 for r in tot if r["total_ok"] and r["item_f1"] == 1.0) / len(tot), 1),
        "flagged": len(fl), "auto_accepted": len(auto),
        "total_acc_auto": pct(auto, "total_ok"), "total_acc_flagged": pct(fl, "total_ok"),
        "sec_per_receipt": round(sum(r["seconds"] for r in res) / n, 1),
    }


if __name__ == "__main__":
    import os
    ds = os.environ.get("DS", "cord")
    for mode in sys.argv[1:]:
        print(ds, mode, json.dumps(summary(score(mode, ds))))
