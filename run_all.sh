#!/bin/bash
# every run behind the readme tables. long: about 2.5 minutes per receipt for the agent, 1 minute for the baselines.
# needs the three servers up (./serve.sh ocr; ./serve.sh jev; ./serve.sh v47) and the data (python prepare_data.py).
# each run is a resumable jsonl in runs/, so it is safe to stop and start again.
cd "$(dirname "$0")/agent"
P=${PYTHON:-python}
mkdir -p ../logs ../runs
for m in agent v47 ocr_v47; do $P eval_run.py $m > ../logs/run_$m.log 2>&1; done
AGENT_NOJEV=1 $P eval_run.py agent_nojev > ../logs/run_agent_nojev.log 2>&1
for m in ocr_v47 agent v47; do DS=cordhard $P eval_run.py $m > ../logs/run_cordhard_$m.log 2>&1; done
if [ -d ../data/sroie ]; then for m in agent v47 ocr_v47; do DS=sroie $P eval_run.py $m > ../logs/run_sroie_$m.log 2>&1; done; fi
# the thinking gguf sometimes leaves the one-shot json in its reasoning trace: recover it before scoring
for f in ../runs/*_v47.jsonl; do $P fix_parse.py $f; done
{ $P score.py agent agent_nojev v47 ocr_v47; DS=cordhard $P score.py agent v47 ocr_v47
  [ -d ../data/sroie ] && DS=sroie $P score.py agent v47 ocr_v47; } | tee ../runs/summary.txt
