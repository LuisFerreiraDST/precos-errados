#!/usr/bin/env bash
# Corre o monitor uma vez (Mac/Linux). Uso: bash arrancar.sh
set -e
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Corra primeiro: bash instalar.sh"; exit 1; }
. .venv/bin/activate
python monitor.py testar-aviso
python monitor.py varrer worten "radio popular" globaldata castro auchan tek4life darty "ldlc es" "amazon es tech" tentativa
python monitor.py varrer moda
