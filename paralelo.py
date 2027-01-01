"""Procura em várias lojas ao mesmo tempo.

Cada loja é lida por um processo próprio (monitor.py varrer --parcial), sempre ao ritmo normal:
nenhuma loja recebe mais pedidos do que antes, só deixam de esperar umas pelas outras.
O processo principal mostra as linhas de todos e junta os resultados no fim.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

from deteccao import Alerta
from lojas import Produto

LIMITE_LOJA_S = 45 * 60  # uma loja presa não pode prender a procura toda


def loja_da_categoria(c: dict) -> str:
    return urlparse(c["url"]).netloc.lower().removeprefix("www.")


def para_dicionario(a: Alerta) -> dict:
    return asdict(a)


def de_dicionario(d: dict) -> Alerta:
    return Alerta(**{**d, "produto": Produto(**d["produto"])})


def _terminar(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if os.name == "nt":  # fecha também o navegador dessa loja
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], creationflags=0x08000000,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        p.terminate()


def correr(grupos: dict[str, int], comando_base: list[str], n: int) -> dict:
    """grupos: {loja: n.º de categorias}. Devolve {"alertas": [...], "lidos": n}."""
    espera = sorted(grupos, key=grupos.get, reverse=True)  # as maiores primeiro
    ativos: dict[str, tuple[subprocess.Popen, Path, float, threading.Thread]] = {}
    total = {"alertas": [], "lidos": 0}
    ecra = threading.Lock()
    flags = 0x08000000 if os.name == "nt" else 0

    def ecoar(p):
        for linha in p.stdout:
            with ecra:
                print(linha.rstrip("\n"), flush=True)

    def parar_tudo(*_):
        for p, *_r in ativos.values():
            _terminar(p)
        sys.exit(130)

    anterior = signal.signal(signal.SIGTERM, parar_tudo)
    with tempfile.TemporaryDirectory(prefix="caca-precos-") as pasta:
        try:
            while espera or ativos:
                while espera and len(ativos) < n:
                    loja = espera.pop(0)
                    saida = Path(pasta) / f"{loja}.json"
                    p = subprocess.Popen([*comando_base, "--loja", loja, "--parcial", str(saida)], stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                         env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=flags)
                    t = threading.Thread(target=ecoar, args=(p,), daemon=True)
                    t.start()
                    ativos[loja] = (p, saida, time.time(), t)
                for loja, (p, saida, inicio, t) in list(ativos.items()):
                    if p.poll() is None:
                        if time.time() - inicio > LIMITE_LOJA_S:
                            print(f"[erro] {loja}: demorou demais; passa à frente", flush=True)
                            _terminar(p)
                        continue
                    t.join(5)
                    del ativos[loja]
                    try:
                        d = json.loads(saida.read_text(encoding="utf-8"))
                        total["alertas"] += [de_dicionario(x) for x in d["alertas"]]
                        total["lidos"] += d["lidos"]
                    except (OSError, ValueError, TypeError):
                        print(f"[erro] {loja}: a leitura desta loja falhou (código {p.returncode})", flush=True)
                time.sleep(0.3)
        except BaseException:
            for p, *_r in ativos.values():
                _terminar(p)
            raise
        finally:
            signal.signal(signal.SIGTERM, anterior)
    return total
