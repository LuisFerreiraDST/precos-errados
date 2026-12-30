"""
Atualizações da app.

A versão mais recente é descrita em versao.json, no repositório público do projeto
(só se lê esse ficheiro e o instalador: nada do utilizador é enviado).

- Instalado pelo instalador (existe "instalado.txt" na pasta do programa): descarrega o
  Caca-Precos-Setup.exe novo, confirma o SHA-256 e corre-o em modo silencioso. O instalador
  espera que a app feche, substitui o programa e volta a abri-la.
- Instalado a partir do zip (com Python): descarrega o código da versão nova e copia-o por cima
  da pasta do programa (a pasta .venv fica), e a app reinicia.

Em ambos os casos os dados (definições, desejos, histórico) estão noutra pasta (dados.py) e
não são tocados.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

from dados import DADOS, PROGRAMA, REPOSITORIO, VERSAO, versao_tuplo

URL_VERSAO = f"https://raw.githubusercontent.com/{REPOSITORIO}/main/versao.json"


def instalado_pelo_instalador() -> bool:
    return (PROGRAMA / "instalado.txt").exists()


def verificar(timeout: float = 15) -> dict:
    """{atual, nova, notas, disponivel, erro}"""
    try:
        r = requests.get(URL_VERSAO, timeout=timeout, headers={"Cache-Control": "no-cache"})
        r.raise_for_status()
        info = r.json()
    except (requests.RequestException, ValueError) as e:
        return {"atual": VERSAO, "disponivel": False, "erro": f"não consegui ver se há versão nova ({type(e).__name__})"}
    nova = str(info.get("versao", "0"))
    return {"atual": VERSAO, "nova": nova, "notas": info.get("notas", ""), "info": info,
            "disponivel": versao_tuplo(nova) > versao_tuplo(VERSAO)}


def _descarregar(url: str) -> bytes:
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    return r.content


def instalar(info: dict) -> str:
    """Descarrega e prepara a versão nova. Devolve o que acontece a seguir (a app deve fechar logo depois)."""
    pasta = DADOS / "atualizacao"
    pasta.mkdir(parents=True, exist_ok=True)
    if instalado_pelo_instalador():
        dados = _descarregar(info["instalador"])
        esperado = (info.get("sha256") or "").lower()
        if not esperado or hashlib.sha256(dados).hexdigest() != esperado:
            raise RuntimeError("o instalador descarregado não confere (SHA-256): atualização cancelada")
        exe = pasta / "Caca-Precos-Setup.exe"
        exe.write_bytes(dados)
        # /S = silencioso; o instalador espera que a app feche e volta a abri-la no fim
        subprocess.Popen([str(exe), "/S"], creationflags=0x00000008 | 0x00000200 if os.name == "nt" else 0,
                         close_fds=True)
        return "instalador"
    # Instalação a partir do zip: copia o código novo por cima (a .venv e os ficheiros locais ficam)
    z = zipfile.ZipFile(io.BytesIO(_descarregar(info["zip"])))
    raiz = z.namelist()[0].split("/")[0] + "/"
    for nome in z.namelist():
        rel = nome[len(raiz):]
        if not rel or nome.endswith("/") or rel.startswith((".venv", ".github")):
            continue
        destino = PROGRAMA / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        with z.open(nome) as f, open(destino, "wb") as out:
            shutil.copyfileobj(f, out)
    exe = sys.executable
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([exe, str(PROGRAMA / "app.py"), "--depois-de-atualizar"], cwd=PROGRAMA, creationflags=flags,
                     close_fds=True, start_new_session=os.name != "nt")
    return "reinicio"
