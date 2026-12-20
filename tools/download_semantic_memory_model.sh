#!/data/data/com.termux/files/usr/bin/bash
# Download the ARM-friendly, Transformers.js-compatible multilingual E5 model.
# Resumable downloads; every artifact is pinned and SHA-256 verified.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${ROOT}/storage/models/multilingual-e5-small"
REV="761b726dd34fb83930e26aab4e9ac3899aa1fa78"
BASE="https://huggingface.co/Xenova/multilingual-e5-small/resolve/${REV}"
mkdir -p "${DEST}/onnx"

if ! command -v curl >/dev/null 2>&1 || ! command -v sha256sum >/dev/null 2>&1; then
  echo "يلزم تثبيت curl و coreutils أولًا: pkg install curl coreutils"
  exit 1
fi

download() {
  local remote="$1" target="$2" expected="$3"
  local url="${BASE}/${remote}"
  echo "تنزيل ${remote}"
  curl --fail --location --retry 5 --retry-delay 2 --continue-at - \
    --output "${DEST}/${target}.part" "${url}"
  local actual
  actual="$(sha256sum "${DEST}/${target}.part" | awk '{print $1}')"
  if [[ "${actual}" != "${expected}" ]]; then
    echo "فشل التحقق من SHA-256: ${target}"
    echo "المتوقع: ${expected}"
    echo "الموجود: ${actual}"
    rm -f "${DEST}/${target}.part"
    exit 2
  fi
  mv "${DEST}/${target}.part" "${DEST}/${target}"
  echo "تم التحقق: ${target}"
}

download "onnx/model_quantized.onnx" "onnx/model_quantized.onnx" "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"
download "config.json" "config.json" "cb99455288675345e1a4f411438d5d0adbba5fbd3a67ea4fb03c015433b996c1"
download "quant_config.json" "quant_config.json" "59d175f15264115f18c698d76e443b5d49fc6c8c599911c421405ef4f236e87d"
download "sentencepiece.bpe.model" "sentencepiece.bpe.model" "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865"
download "special_tokens_map.json" "special_tokens_map.json" "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7"
download "tokenizer.json" "tokenizer.json" "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"
download "tokenizer_config.json" "tokenizer_config.json" "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b"

echo
echo "اكتمل تنزيل ملفات النموذج والتحقق منها."
echo "المسار: ${DEST}"
echo "ملاحظة: وجود الملفات لا يعني أن محرك الاستدلال قد تم دمجه بعد."
