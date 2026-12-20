#!/usr/bin/env bash
# Caça-Preços em Mac/Linux. Uso: bash instalar.sh   (depois: .venv/bin/python app.py)
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Python 3 não encontrado. Instale em https://www.python.org/downloads/"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip -q
pip install -r requirements.txt -q
python -m playwright install chromium
[ -f config.toml ] || cp config.exemplo.toml config.toml
echo "Pronto! Abra a app com: .venv/bin/python app.py"
