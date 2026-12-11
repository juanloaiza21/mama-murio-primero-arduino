#!/usr/bin/env bash
# Crea un par de puertos serial virtuales conectados entre sí (Linux / macOS).
#
#   TouchDesigner (Serial DAT)  ->  /tmp/ttyPAPA_TD
#   simulador (papa_sim.py)     ->  /tmp/ttyPAPA_SIM
#
# Déjalo corriendo en una terminal aparte. Ctrl+C lo cierra y borra los enlaces.
# En Windows usa com0com (ver README).
set -euo pipefail

command -v socat >/dev/null || {
  echo "Falta socat. macOS: brew install socat   Debian/Ubuntu: sudo apt install socat" >&2
  exit 1
}

TD_LINK=${PAPA_TD_PORT:-/tmp/ttyPAPA_TD}
SIM_LINK=${PAPA_SIM_PORT:-/tmp/ttyPAPA_SIM}

echo "Puerto para TouchDesigner : $TD_LINK"
echo "Puerto para el simulador  : $SIM_LINK"
echo "(Ctrl+C para cerrar)"
# raw,echo=0: sin eco ni procesado de líneas, como un puerto USB serial real.
exec socat -d pty,raw,echo=0,link="$TD_LINK" pty,raw,echo=0,link="$SIM_LINK"
