#!/usr/bin/env bash
# Constrói instalador/Caca-Precos-Setup.exe a partir de Linux (precisa de: makensis, curl, pip, unzip).
#   bash instalador/construir.sh
set -euo pipefail
cd "$(dirname "$0")"
RAIZ=$(cd .. && pwd)
PY=3.13.17
VERSAO=$(python3 -c "import sys; sys.path.insert(0, '$RAIZ'); import dados; print(dados.VERSAO)")
TMP=${TMPDIR:-/tmp}/caca-precos-instalador
rm -rf stage && mkdir -p stage/python stage/app "$TMP"

# 1) Python oficial para Windows (versão "embeddable") + bibliotecas
[ -f "$TMP/python-$PY-embed-amd64.zip" ] || curl -fsSL -o "$TMP/python-$PY-embed-amd64.zip" \
  "https://www.python.org/ftp/python/$PY/python-$PY-embed-amd64.zip"
unzip -q "$TMP/python-$PY-embed-amd64.zip" -d stage/python
"${PYTHON:-python3}" -m pip download -q --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp \
  -d "$TMP/wheels" -r "$RAIZ/requirements.txt"
mkdir -p stage/python/Lib/site-packages
for w in "$TMP"/wheels/*.whl; do unzip -q -o "$w" -d stage/python/Lib/site-packages; done
# o Python embutido só vê o que está no ficheiro ._pth
PTH=$(ls stage/python/python3*._pth)
printf 'python313.zip\n.\nLib\\site-packages\n..\\app\nimport site\n' > "$PTH"

# 2) O programa (o que está no git, sem os scripts da instalação antiga)
git -C "$RAIZ" archive HEAD | tar -x -C stage/app
rm -rf stage/app/instalador stage/app/instalar.bat stage/app/instalar.sh "stage/app/Abrir Caça-Preços.bat"

# 3) Instalador
makensis -V2 -DVERSAO="$VERSAO" Caca-Precos.nsi
sha256sum Caca-Precos-Setup.exe

# Publicar uma versão nova (à mão): suba VERSAO em dados.py, construa, ponha o sha256 e a versão em
# versao.json no ramo main, e substitua o Caca-Precos-Setup.exe do ramo "downloads".
