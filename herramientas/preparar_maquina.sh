#!/usr/bin/env bash
# Instala en la máquina de GitHub los programas que pide un turno, sin quedarse colgado si el almacén va lento.
#
#   bash herramientas/preparar_maquina.sh [--navegador] paquete...
#
# Primero solo DESCARGA, con reloj: si el almacén de siempre (el de Azure) va a gotas, se corta y se sigue con el almacén
# oficial de Ubuntu (lo ya bajado se aprovecha). Instalar va aparte, con todo ya bajado, para no dejarlo a medias.
# --navegador: además Playwright con Chromium y las piezas del sistema que necesita.
set -uo pipefail
PLAYWRIGHT="playwright@1.63.0"
RAPIDO="${RAPIDO:-120}"      # segundos para bajarlo del almacén de siempre
LENTO="${LENTO:-420}"        # segundos para bajarlo del oficial
OPC=(-y -qq -o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20)

navegador=0
[ "${1:-}" = "--navegador" ] && { navegador=1; shift; }
paquetes=("$@")
con_deps=()

lista() {   # la lista de paquetes del almacén; $1: segundos
  sudo timeout -k 10 "$1" apt-get update "${OPC[@]}" || echo "almacén: la lista no se ha actualizado del todo; sigo"
}
bajar() {   # $1: segundos
  sudo timeout -k 10 "$1" apt-get install "${OPC[@]}" --download-only "${paquetes[@]}" > /dev/null
}
al_oficial() {
  echo "almacén: el de siempre va lento o no contesta; sigo con el oficial de Ubuntu"
  [ -f /etc/apt/apt-mirrors.txt ] && sudo sed -i '/azure\.archive\.ubuntu\.com/d' /etc/apt/apt-mirrors.txt
  sudo find /etc/apt \( -name '*.list' -o -name '*.sources' \) -exec sed -i 's/azure\.archive\.ubuntu\.com/archive.ubuntu.com/g' {} +
}

lista 60
if [ "$navegador" = 1 ]; then
  npm install --no-save --silent "$PLAYWRIGHT" || exit 1
  # las piezas del sistema que le faltan a Chromium, para bajarlas con el mismo reloj; si no se entiende lo que contesta
  # Playwright, las instala él
  faltan=$(npx playwright install-deps --dry-run chromium 2>&1)
  piezas=$(sed -nE 's/^  ([a-z0-9][a-z0-9.+:-]*)$/\1/p' <<< "$faltan")
  if [ -n "$piezas" ] && grep -q "Missing system dependencies" <<< "$faltan"; then
    mapfile -t -O "${#paquetes[@]}" paquetes <<< "$piezas"
  elif ! grep -q "All system dependencies are installed" <<< "$faltan"; then
    con_deps=(--with-deps)
  fi
fi

if [ "${#paquetes[@]}" -gt 0 ]; then
  if ! bajar "$RAPIDO"; then
    al_oficial
    lista 90
    bajar "$LENTO" || echo "almacén: el oficial tampoco lo ha bajado todo a tiempo; último intento al instalar"
  fi
  sudo timeout -k 30 900 apt-get install "${OPC[@]}" "${paquetes[@]}" > /dev/null || exit 1
fi

if [ "$navegador" = 1 ]; then
  timeout -k 10 300 npx playwright install "${con_deps[@]}" chromium > /dev/null \
    || timeout -k 10 600 npx playwright install "${con_deps[@]}" chromium > /dev/null || exit 1
fi
