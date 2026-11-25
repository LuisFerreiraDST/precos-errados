#!/usr/bin/env bash
# Prepara o monitor de preços (Mac/Linux). Uso: bash instalar.sh
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Python 3 não encontrado. Instale em https://www.python.org/downloads/"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m playwright install chromium
[ -f config.toml ] || cp config.exemplo.toml config.toml
echo
echo "Pronto! 1) Ponha o token e o chat id do Telegram em config.toml (ver README.md)."
echo "        2) Depois corra: bash arrancar.sh"
