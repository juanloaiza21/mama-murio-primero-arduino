#!/usr/bin/env bash
# Compila simavr (el emulador del ATmega328P) para Windows. Ejecutar UNA vez en la terminal
# «MSYS2 UCRT64»:
#
#   bash tools/build_simavr.sh
#
# Queda en ~/build/simavr, que es donde el reproductor lo busca. En Linux no hace falta:
#   apt install simavr libsimavr-dev libelf-dev
set -euo pipefail

SIMAVR_COMMIT=${SIMAVR_COMMIT:-13d4ed32433ad7a37bb757b7e0f7dbb5373396c0}   # la versión con la que se probó

pacman -S --needed --noconfirm mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-libelf \
  mingw-w64-ucrt-x86_64-pkgconf git make
mkdir -p ~/build && cd ~/build
[ -d simavr ] || git clone https://github.com/buserror/simavr.git
git -C simavr cat-file -e "$SIMAVR_COMMIT^{commit}" 2>/dev/null || git -C simavr fetch --depth 1 origin "$SIMAVR_COMMIT"
git -C simavr checkout -q "$SIMAVR_COMMIT"
make -C simavr/simavr RELEASE=1
ls simavr/simavr/obj-*/libsimavr.a
echo "Listo: simavr compilado."
