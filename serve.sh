#!/bin/bash
# start the three minicpm servers on one 12 gb gpu. usage: ./serve.sh ocr|jev|v47|stop
# MODELS = folder with the ggufs (setup.sh fills it). IMAGE = a llama.cpp server image with cuda, b12190 or newer.
# the readme numbers came from a local build of llama.cpp f7591a6 (b12190) with these same flags.
A=$(cd "$(dirname "$0")" && pwd)
M=${MODELS:-$A/models}
IMAGE=${IMAGE:-ghcr.io/ggml-org/llama.cpp:server-cuda}
RUN="docker run -d --gpus all -u $(id -u):$(id -g) --network host -v $M:/m:ro"
case "$1" in
ocr) docker rm -f mc-ocr >/dev/null 2>&1
  # official deploy guide flags (q8 + f16 4x mmproj + dspark draft)
  $RUN --rm --name mc-ocr $IMAGE -m /m/ocr/MiniCPM-OCR-1_0-Q8_0.gguf --mmproj /m/ocr/mmproj-model-f16-4x.gguf \
    --model-draft /m/ocr/dspark-MiniCPM-OCR-1_0-Q8_0.gguf --spec-type draft-dspark --spec-draft-n-max 15 \
    -ngl 99 --gpu-layers-draft 99 --flash-attn on -c 16384 -np 2 --host 127.0.0.1 --port 18610 --alias minicpm-ocr --jinja --reasoning off --cache-ram 0 ;;
jev) docker rm -f mc-jev >/dev/null 2>&1
  $RUN --name mc-jev $IMAGE -m /m/jev/MiniCPM-OCR-Jev-Q8_0.gguf --mmproj /m/jev/mmproj-model-f16.gguf \
    -ngl 99 -c 16384 -np 1 --host 127.0.0.1 --port 18611 ;;
v47) docker rm -f mc-v47 >/dev/null 2>&1
  # the brain. NCPU = layers whose experts stay on cpu (99 = all). thinking gguf, official instruct sampling.
  $RUN --rm --name mc-v47 $IMAGE -m /m/v47/thinking/MiniCPM-V-4_7-35B-A3B-mix_q3gud_im-thinking.gguf --mmproj /m/v47/mmproj-model-f16.gguf \
    -ngl 99 --n-cpu-moe ${NCPU:-99} --flash-attn on -c ${CTX:-32768} -np 1 -t ${THREADS:-6} -b ${UB:-2048} -ub ${UB:-2048} --host 127.0.0.1 --port 18612 --alias minicpm-v47 --jinja --cache-ram 0 --no-mmproj-offload \
    --temp 0.7 --top-p 0.95 --top-k 100 --min-p 0 --presence-penalty 0 --repeat-penalty 1.03 ;;
stop) docker rm -f mc-ocr mc-jev mc-v47 ;;
*) echo "usage: $0 ocr|jev|v47|stop" ;;
esac
