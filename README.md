# receipt agent: MiniCPM-V 4.7 + MiniCPM-OCR + Jev, all local on one RTX 3060

A photo of a receipt goes in. A ledger entry comes out (items, subtotal, tax, service, discount, total), plus a list of fields a human should check.

Three OpenBMB models, each with one job:

| role | model | how it runs |
| --- | --- | --- |
| brain: plans, decides what to read, checks math, submits | MiniCPM-V-4.7-35B-A3B (thinking gguf, mix_q3gud_im) | llama.cpp, experts on cpu, ~42 tok/s |
| eyes: reads any region of the photo | MiniCPM-OCR 1.0 (Q8_0 + DSpark draft) | llama.cpp, ~1-2 s per read |
| self-check: scores every read 0-1 | MiniCPM-OCR Jev (Q8_0) | llama.cpp `/v1/systemone` |

Tools the brain can call:

- `read_region(box)`: crop (edges snapped into whitespace so no letter is cut), OCR it, score it with Jev. If Jev says < 0.5, sample 3 more candidates (the official tts recipe: temp 0.7, top_p 0.8, top_k 20) and keep the one Jev likes best.
- `calc(expr)`: exact arithmetic, so "do the items add up to the total" is checked, not guessed.
- `submit(entry)`: final answer plus a `review` list.

Everything runs on one RTX 3060 12 GB + 16 GB RAM (10.2 GB VRAM for all three servers). No receipt leaves the machine.

![degraded CORD-v2: totals correct, and wrong totals that were not flagged](visuals/hard_chart.png)

Built for the OpenBMB MiniCPM Spark Program S2 (MiniCPM × Agents).

## results

All runs: 100 receipts per set, same models, everything local. "exact receipt" = total right and every line item (name + price) right. Percentages for each field are over the receipts that have that field (95 of 100 CORD receipts have a total, 65 a subtotal, 41 tax).

**CORD-v2 test (real receipt photos)**

| setup | total | subtotal | tax | line price F1 | exact receipt | flagged | s / receipt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V 4.7 alone | 98.9 | 92.3 | 92.7 | 92.5 | 58.9 | - | 65 |
| OCR + V 4.7, one shot | 100 | 98.5 | 95.1 | 93.7 | 69.5 | - | 67 |
| agent without Jev | 100 | 98.5 | 90.2 | 93.7 | 65.3 | 3 | - |
| **agent** | **100** | **98.5** | **95.1** | **95.2** | **69.5** | 11 | 138 |

**CORD-v2 degraded (same photos at 700 px, blur 0.8, jpeg q30; our own degradation)**

| setup | total | subtotal | tax | line price F1 | exact receipt | wrong totals, not flagged | s / receipt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V 4.7 alone | 89.5 | 78.5 | 68.3 | 79.7 | 33.7 | 10 | 55 |
| OCR + V 4.7, one shot | 94.7 | 84.6 | 78.0 | 84.3 | 42.1 | 5 | 54 |
| **agent** | **96.8** | **86.2** | **85.4** | **86.2** | **48.4** | 0 (3 wrong, all flagged) | 161 |

The agent flagged 35 of the 95 degraded receipts that have a total. All 60 totals it accepted without a flag were right.

**SROIE test (first 100 scanned receipts, totals only)**

| setup | total | wrong totals, not flagged | s / receipt |
| --- | --- | --- | --- |
| V 4.7 alone | 96.0 | 4 | 81 |
| OCR + V 4.7, one shot | 98.0 | 2 | 72 |
| **agent** | **99.0** | 1 (13 flagged in all) | 152 |

What holds up (paired sign tests on the same receipts):

- The agent beats V 4.7 alone: exact receipts on clean CORD (12 vs 2, p = 0.013), and exact receipts (17 vs 3, p = 0.003) and totals (7 vs 0, p = 0.016) on degraded CORD.
- The agent does **not** beat OCR + V 4.7 one shot by a significant margin anywhere. Clean CORD exact receipts are tied (8 vs 8). Degraded CORD leans to the agent (exact 9 vs 3, p = 0.15; totals 2 vs 0, p = 0.5). SROIE differs by one receipt, and that one is a baseline run that finished thinking without writing an answer.
- Most of the gain over V 4.7 alone comes from giving it the OCR text.
- Jev: the agent with Jev vs without is not significant either on these samples (exact 8 vs 4, p = 0.39; tax 2 receipts). What Jev clearly changes is review: 11 flags vs 3.
- The agent's real added value is review routing on hard photos: no silent wrong totals on the degraded set. The cost is 3x the time and a review queue of 37% of receipts there. On SROIE its one wrong total was not flagged, so this is not a guarantee.

Jev in the loop on clean CORD: 692 reads, 161 scored < 0.5 and got resampled, and a sampled candidate won 99 times.

## moments worth showing (visuals/)

![cord_002: COCONUT SLEET re-read as COCONUT JELLY](visuals/cord_002.png)

- `cord_002.png`: OCR read "COCONUT SLEET". Jev scored it 0.29. The agent re-read a tighter box, got "COCONUT JELLY" (0.68), checked 24,000 + 4,000 = 28,000, submitted.
- `cord_022.png`: greedy read of the item lines scored 0.01, a sampled candidate scored 0.97 and was kept.
- `cord_004.png`: a hard photo. OCR read the change as 28,400 in several reads. In its reasoning (no calc tool call on this run) the agent saw 200,000 - 174,600 = 25,400 and flagged the mismatch. Ground truth: 25,400. This card also shows a Jev miss: OCR invented "The quick brown fox..." on a crop and Jev gave it 0.57, the highest score on that receipt.

## honest notes

- On blurred areas (CORD blurs shop names) MiniCPM-OCR sometimes invents Chinese text. Jev usually scores it near 0, but once gave a hallucinated line 0.8 (cord_034).
- The agent sometimes expands names the receipt cuts off ("CHEESEC" -> "CHEESECAKE"). That's nicer for a ledger but costs item-name F1.
- V 4.7 (thinking gguf) sometimes puts its final JSON inside the reasoning trace. The baselines parse it from there too (5 receipts for V 4.7 alone, 18 for OCR + V 4.7); without that, V 4.7 alone drops to 93.7 on totals.
- The agent uses V 4.7's thinking gguf with the official instruct sampling. OpenBMB's default for this model is thinking off. All V 4.7 runs here have thinking on.
- The degraded set is our own, not a published benchmark. CORD itself blurs shop names and addresses.
- Without recovering JSON from the reasoning trace, V 4.7 alone is 93.7 on clean CORD totals instead of 98.9.
- The first 16 agent receipts ran while the box was swapping (host prompt cache bug, see below), so their timings are inflated. s / receipt above uses the rest.
- Jev needs a render of the candidate text. The official renderer couldn't be used here, so `clients.py` copies its css, markdown (nl2br) and width rules. Scores may differ slightly from the official service; rankings should hold.

## run it

Needs an NVIDIA GPU with 12 GB, about 16 GB RAM, docker with the nvidia runtime, and Python 3.12.

```bash
pip install -r requirements.txt && playwright install chromium
pip install huggingface_hub      # for the hf cli
./setup.sh                       # downloads the four ggufs into ./models
./serve.sh ocr && ./serve.sh jev && ./serve.sh v47
python prepare_data.py           # CORD-v2 test + the degraded copy (add "sroie" for SROIE)

cd agent
python agent.py ../data/cord/img/cord_002.png        # one receipt, prints the entry and the trace
python eval_run.py agent 5                           # first 5 CORD receipts -> runs/cord_agent.jsonl
python score.py agent
python viz.py ../runs/cord_agent.jsonl cord_002 ../visuals/cord_002.png
```

`./run_all.sh` runs every table above (many hours on a 3060). `./serve.sh stop` stops the servers.

Notes on the servers:

- `serve.sh` uses the official llama.cpp server image. The numbers above came from a local build of llama.cpp master f7591a6 (b12190) with the same flags. I checked that the official image (b12199) accepts every flag, but I have not re-run the eval on it.
- `--cache-ram 0` on OCR and V 4.7: the default 8 GB host prompt cache per server pushed the box into swap and dropped V 4.7 from 42 to 2 tok/s.
- V 4.7 `--no-mmproj-offload`, ctx 32k, ub 2048, all experts on cpu; Jev `-c 16384 -np 1`. Jev's vision encoder needs ~1 GB headroom on big photos or it OOMs and segfaults.
- The brain sees the photo capped at 1600 px; the OCR tool always reads the full-res photo.

## files

- `agent/agent.py` loop + tools, `agent/clients.py` model clients + Jev renderer
- `agent/eval_run.py` (modes v47, ocr_v47, agent, agent_nojev; `DS=cord|sroie|cordhard`), `agent/score.py`, `agent/viz.py` trace cards
- `prepare_data.py` builds `data/` (byte-identical to the sets these runs used)
- `runs/cord_*.jsonl`, `runs/cordhard_*.jsonl`: every CORD run with full traces, so the tables can be re-scored without a GPU. `runs/summary.txt` has the score lines for all three sets.
- The SROIE traces are not in the repo: they contain the full text of real shop receipts. `prepare_data.py sroie` + `run_all.sh` makes them again.
- `visuals/` trace cards and the chart

## credits and licenses

- Code: Apache-2.0.
- Models: [MiniCPM-V 4.7](https://huggingface.co/openbmb/MiniCPM-V-4.7-35B-A3B-gguf), [MiniCPM-OCR 1.0](https://huggingface.co/openbmb/MiniCPM-OCR-1.0-gguf) and [MiniCPM-OCR Jev](https://huggingface.co/openbmb/MiniCPM-OCR-Jev-gguf) by [OpenBMB](https://github.com/OpenBMB).
- The Jev render css and rules in `agent/clients.py` follow the official renderer in [OpenBMB/MiniCPM-OCR](https://github.com/OpenBMB/MiniCPM-OCR) (Apache-2.0).
- Receipts: [CORD-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) (Park et al., NAVER CLOVA, CC-BY-4.0). The cards in `visuals/` and the traces in `runs/` show CORD receipts. SROIE is from the ICDAR 2019 SROIE challenge.
