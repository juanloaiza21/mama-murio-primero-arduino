#!/usr/bin/env bash
# Genera cortos de PRUEBA para verificar el sorteo sin repetir:
# 640x480, 25 fps, un número grande en pantalla (testsrc + drawtext) y un tono
# distinto por corto (mono, para el auricular). Duraciones distintas.
#
#   tools/make_test_shorts.sh            # 6 cortos en media/shorts
#   tools/make_test_shorts.sh 4 /tmp/x   # 4 cortos en /tmp/x
#
# Requiere ffmpeg con libx264, aac y drawtext.
set -euo pipefail

COUNT=${1:-6}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${2:-$ROOT/media/shorts}

command -v ffmpeg >/dev/null || { echo "Falta ffmpeg" >&2; exit 1; }
mkdir -p "$OUT"

# Una fuente para drawtext (cualquier TrueType sirve).
FONT=${FONT:-}
if [ -z "$FONT" ] && command -v fc-match >/dev/null; then
  FONT=$(fc-match -f '%{file}' 'sans:bold' 2>/dev/null || true)
fi
for f in /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf \
         /System/Library/Fonts/Supplemental/Arial\ Bold.ttf \
         /Library/Fonts/Arial\ Bold.ttf \
         /usr/share/fonts/TTF/DejaVuSans-Bold.ttf; do
  [ -n "$FONT" ] && [ -f "$FONT" ] && break
  [ -f "$f" ] && FONT=$f
done
# Windows (Git Bash): el filtro de ffmpeg no admite una ruta con «C:», así que se usa una
# copia temporal de Arial con ruta relativa, dentro de la carpeta de salida.
if { [ -z "$FONT" ] || [ ! -f "$FONT" ]; } && command -v cygpath >/dev/null; then
  WINFONT="$(cygpath -W)/Fonts/arialbd.ttf"
  if [ -f "$WINFONT" ]; then
    OUT=$(cd "$OUT" && pwd)
    cp "$WINFONT" "$OUT/fuente_tmp.ttf"
    trap 'rm -f "$OUT/fuente_tmp.ttf"' EXIT
    cd "$OUT"
    FONT=fuente_tmp.ttf
  fi
fi
[ -n "$FONT" ] && [ -f "$FONT" ] || { echo "No encontré una fuente; define FONT=/ruta/a/fuente.ttf" >&2; exit 1; }

for i in $(seq 1 "$COUNT"); do
  n=$(printf '%02d' "$i")
  dur=$((4 + i))                    # 5, 6, 7, ... segundos
  freq=$((220 + 110 * (i - 1)))     # un tono distinto por corto
  file="$OUT/corto_$n.mp4"
  ffmpeg -y -loglevel error \
    -f lavfi -i "testsrc=size=640x480:rate=25:duration=$dur" \
    -f lavfi -i "sine=frequency=$freq:sample_rate=44100:duration=$dur" \
    -vf "drawbox=x=120:y=70:w=400:h=340:color=black@0.75:t=fill,\
drawtext=fontfile='$FONT':text='$i':fontsize=300:fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2-20,\
drawtext=fontfile='$FONT':text='${dur} s - ${freq} Hz':fontsize=28:fontcolor=yellow:x=(w-text_w)/2:y=h-90" \
    -c:v libx264 -pix_fmt yuv420p -g 1 -crf 23 \
    -c:a aac -b:a 96k -ac 1 -movflags +faststart -shortest "$file"
  echo "creado $file (${dur} s, ${freq} Hz)"
done
