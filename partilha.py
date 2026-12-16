"""
Partilha de dados entre o computador de casa e a cloud (GitHub Actions / relatório diário).

Cada lado escreve o seu ficheiro no ramo `dados` do repositório GitHub: o computador de casa
escreve casa.json e o GitHub Actions escreve nuvem.json (preços das últimas 48 h e avisos já
enviados). O ramo é substituído de cada vez (um só commit, sem histórico), mantendo o ficheiro
do outro lado, para o repositório não crescer.

Antes de cada leitura, `importar` junta o ficheiro do outro lado: os preços contam para
"mesmo modelo noutras lojas", medianas e relatório, e os avisos entram no histórico, para
nenhum dos dois repetir um aviso que o outro já mandou. O relatório diário junta os dois.
"""
from __future__ import annotations

import base64
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.github.com"
import os

RAMO = "dados"
ORIGENS = ("casa", "nuvem")


def origem(cfg: dict) -> str:
    """'casa' (computador) ou 'nuvem' (GitHub Actions, que define PRECOS_ORIGEM=nuvem)."""
    return os.environ.get("PRECOS_ORIGEM") or cfg.get("origem") or "casa"


def token(cfg: dict) -> str:
    return cfg.get("github_token") or os.environ.get("PRECOS_GITHUB_TOKEN") or ""


def _url_raw(repo: str, nome: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{RAMO}/{nome}.json"


def exportar(db: sqlite3.Connection, cfg: dict, lojas: set[str] | None = None) -> bool:
    """Envia os preços das últimas 48 h (das lojas indicadas) e os avisos das últimas 48 h."""
    chave, repo, nome = token(cfg), cfg.get("github_repo"), origem(cfg)
    if not chave or not repo:
        return False
    desde = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    filtro, args = "", [desde]
    if lojas:
        filtro = f" AND p.loja IN ({','.join('?' * len(lojas))})"
        args += sorted(lojas)
    precos = db.execute(
        f"""SELECT p.url, p.loja, p.nome, p.ean, p.modelo, pc.quando, pc.preco, pc.preco_referencia
            FROM produtos p JOIN precos pc ON pc.url = p.url WHERE pc.quando >= ?{filtro}""", args
    ).fetchall()
    alertas = db.execute(
        "SELECT url, quando, preco, motivo, nivel FROM alertas WHERE quando >= ?", (desde,)
    ).fetchall()
    dados = {
        "gerado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "precos": [list(r) for r in precos],
        "alertas": [list(r) for r in alertas],
    }
    conteudo = json.dumps(dados, ensure_ascii=False, separators=(",", ":"))
    cab = {"Authorization": f"Bearer {chave}", "Accept": "application/vnd.github+json"}
    try:
        # Árvore atual do ramo (para manter o ficheiro do outro lado), se o ramo já existir
        base = None
        atual = requests.get(f"{API}/repos/{repo}/git/ref/heads/{RAMO}", headers=cab, timeout=30)
        if atual.ok:
            c = requests.get(f"{API}/repos/{repo}/git/commits/{atual.json()['object']['sha']}", headers=cab, timeout=30)
            if c.ok:
                base = c.json()["tree"]["sha"]
        # Commit órfão (sem histórico) e o ramo passa a apontar para ele
        blob = requests.post(f"{API}/repos/{repo}/git/blobs", headers=cab, timeout=60,
                             json={"content": base64.b64encode(conteudo.encode()).decode(), "encoding": "base64"})
        blob.raise_for_status()
        corpo = {"tree": [{"path": f"{nome}.json", "mode": "100644", "type": "blob", "sha": blob.json()["sha"]}]}
        if base:
            corpo["base_tree"] = base
        arvore = requests.post(f"{API}/repos/{repo}/git/trees", headers=cab, timeout=30, json=corpo)
        arvore.raise_for_status()
        commit = requests.post(f"{API}/repos/{repo}/git/commits", headers=cab, timeout=30,
                               json={"message": f"Dados de {nome} ({dados['gerado']})",
                                     "tree": arvore.json()["sha"], "parents": []})
        commit.raise_for_status()
        sha = commit.json()["sha"]
        r = requests.patch(f"{API}/repos/{repo}/git/refs/heads/{RAMO}", headers=cab, timeout=30,
                           json={"sha": sha, "force": True})
        if r.status_code == 422:  # o ramo ainda não existe
            r = requests.post(f"{API}/repos/{repo}/git/refs", headers=cab, timeout=30,
                              json={"ref": f"refs/heads/{RAMO}", "sha": sha})
        r.raise_for_status()
        destino = "a cloud" if nome == "casa" else "o computador de casa"
        print(f"  Partilha: {len(precos)} preços e {len(alertas)} avisos enviados para {destino}.")
        return True
    except requests.RequestException as e:
        detalhe = getattr(getattr(e, "response", None), "text", "")[:200]
        print(f"[aviso] Partilha com a cloud falhou: {e} {detalhe}")
        return False


def importar(db: sqlite3.Connection, cfg: dict, todos: bool = False) -> int:
    """Junta à base de dados os preços e avisos do outro lado (ou de ambos, com todos=True)."""
    repo = cfg.get("github_repo")
    if not repo or not cfg.get("importar_casa", True):
        return 0
    eu = origem(cfg)
    total = 0
    for nome in ORIGENS:
        if nome == eu and not todos:
            continue
        try:
            r = requests.get(_url_raw(repo, nome), timeout=60)
            if r.status_code == 404:
                continue
            r.raise_for_status()
            dados = r.json()
        except (requests.RequestException, ValueError) as e:
            print(f"[aviso] Não consegui ler os dados de {nome}: {e}")
            continue
        n = 0
        for url, loja, nome_p, ean, modelo, quando, preco, ref in dados.get("precos", []):
            db.execute("INSERT OR IGNORE INTO produtos(url, loja, criado) VALUES (?,?,?)", (url, loja, quando))
            db.execute("UPDATE produtos SET nome=?, ean=COALESCE(?, ean), modelo=COALESCE(?, modelo) WHERE url=?",
                       (nome_p, ean, modelo, url))
            if not db.execute("SELECT 1 FROM precos WHERE url=? AND quando=?", (url, quando)).fetchone():
                db.execute("INSERT INTO precos VALUES (?,?,?,?)", (url, quando, preco, ref))
                n += 1
        for url, quando, preco, motivo, nivel in dados.get("alertas", []):
            if not db.execute("SELECT 1 FROM alertas WHERE url=? AND quando=?", (url, quando)).fetchone():
                db.execute("INSERT INTO alertas(url, quando, preco, motivo, nivel) VALUES (?,?,?,?,?)",
                           (url, quando, preco, motivo, nivel))
        db.commit()
        if n:
            quem = "do computador de casa" if nome == "casa" else "da cloud"
            print(f"  Dados {quem}: {n} preços novos (enviados {dados.get('gerado', '?')}).", flush=True)
        total += n
    return total
