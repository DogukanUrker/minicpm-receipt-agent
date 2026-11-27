#!/bin/bash
# download the minicpm ggufs into MODELS (default ./models). needs the hf cli: pip install huggingface_hub
set -eu
A=$(cd "$(dirname "$0")" && pwd)
M=${MODELS:-$A/models}
mkdir -p "$M"
hf download openbmb/MiniCPM-OCR-1.0-gguf MiniCPM-OCR-1_0-Q8_0.gguf mmproj-model-f16-4x.gguf --local-dir "$M/ocr"
hf download openbmb/MiniCPM-OCR-1.0-DSpark-gguf dspark-MiniCPM-OCR-1_0-Q8_0.gguf --local-dir "$M/ocr"
hf download openbmb/MiniCPM-OCR-Jev-gguf MiniCPM-OCR-Jev-Q8_0.gguf mmproj-model-f16.gguf --local-dir "$M/jev"
hf download openbmb/MiniCPM-V-4.7-35B-A3B-gguf thinking/MiniCPM-V-4_7-35B-A3B-mix_q3gud_im-thinking.gguf mmproj-model-f16.gguf --local-dir "$M/v47"
du -sh "$M"/*
