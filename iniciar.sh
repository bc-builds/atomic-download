#!/usr/bin/env bash
# Mac y Linux. Para usarla desde el móvil: ./iniciar.sh --wifi
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
echo "Comprobando actualizaciones…"
.venv/bin/python -m pip install -q --disable-pip-version-check -U -r requirements.txt \
  || echo "No he podido actualizar; sigo con lo que hay."
exec .venv/bin/python app.py "$@"
