"""re-parse one-shot baseline rows whose json landed in the thinking trace. usage: fix_parse.py runs/x.jsonl"""
import json, sys
from eval_run import parse_json
p = sys.argv[1]; rows = [json.loads(l) for l in open(p)]; n = 0
for r in rows:
    if not r.get("entry") and r.get("thinking"):
        e = parse_json(r["thinking"])
        if e: r["entry"] = e; r["parsed_from"] = "thinking"; n += 1
open(p, "w").writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
print(p, "fixed", n)
