#!/usr/bin/env bash
# Extrae el audio de cada corto a un .wav mono junto al video (corto_01.mp4 -> corto_01.wav).
# Solo hace falta si TouchDesigner no lee el audio del .mp4; luego pon
# AUDIO_EXTENSION = '.wav' en el Text DAT papa_config.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DIR=${1:-$ROOT/media/shorts}
shopt -s nullglob
for f in "$DIR"/*.mp4 "$DIR"/*.mov "$DIR"/*.m4v; do
  out="${f%.*}.wav"
  ffmpeg -y -loglevel error -i "$f" -vn -ac 1 -ar 44100 -c:a pcm_s16le "$out"
  echo "creado $out"
done
