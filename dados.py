"""
Onde ficam os dados do utilizador, separados dos ficheiros do programa.

O programa (código, categorias.toml, a janela) pode ser substituído por uma versão
nova a qualquer momento. Os dados do Luis ficam numa pasta própria que nenhuma
atualização toca:

  Windows: %LOCALAPPDATA%\\Caça-Preços
  Linux/Mac: ~/.local/share/caca-precos

  config.toml     definições (Telegram, tamanhos, intervalos…)
  desejos.toml    lista de desejos (inclui os juntados pelo botão ⭐ do Telegram)
  precos.db       histórico de preços, avisos, silenciados
  monitor.log, app.log, cópias de segurança (se não houver OneDrive), perfil da janela

A variável de ambiente CACA_PRECOS_DADOS muda a pasta (útil para testes).
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

VERSAO = "2.0.0"
REPOSITORIO = "LuisFerreiraDST/precos-errados"

PROGRAMA = Path(__file__).resolve().parent


def _pasta_dados() -> Path:
    if os.environ.get("CACA_PRECOS_DADOS"):
        return Path(os.environ["CACA_PRECOS_DADOS"]).expanduser()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Caça-Preços"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "caca-precos"


DADOS = _pasta_dados()

# Ficheiros que, em versões antigas, ficavam na pasta do programa
_ANTIGOS = ("config.toml", "desejos.toml", "precos.db", "precos.db-wal", "precos.db-shm", "monitor.log",
            "relatorio.html", ".estado_app.json", ".telegram_offset")


def preparar() -> Path:
    """Cria a pasta de dados, traz os dados de uma instalação antiga e põe os ficheiros iniciais."""
    DADOS.mkdir(parents=True, exist_ok=True)
    marca = DADOS / ".migrado"
    if not marca.exists() and PROGRAMA != DADOS:
        # A base de dados vai junta com os ficheiros WAL (copiar só um deixava-a incoerente)
        if (PROGRAMA / "precos.db").exists() and not (DADOS / "precos.db").exists():
            for n in ("precos.db", "precos.db-wal", "precos.db-shm"):
                if (PROGRAMA / n).exists():
                    shutil.copy2(PROGRAMA / n, DADOS / n)
        for n in _ANTIGOS:
            if n.startswith("precos.db"):
                continue
            if (PROGRAMA / n).exists() and not (DADOS / n).exists():
                shutil.copy2(PROGRAMA / n, DADOS / n)
        marca.write_text("Dados trazidos da pasta do programa. Os originais ficaram lá e já não são usados.\n",
                         encoding="utf-8")
    for nome, modelo in (("config.toml", "config.exemplo.toml"), ("desejos.toml", "desejos.exemplo.toml")):
        if not (DADOS / nome).exists() and (PROGRAMA / modelo).exists():
            shutil.copy2(PROGRAMA / modelo, DADOS / nome)
    return DADOS


def versao_tuplo(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.strip().lstrip("v").split("."))
    except ValueError:
        return (0,)
