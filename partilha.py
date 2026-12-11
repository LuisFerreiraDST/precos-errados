"""
Partilha de dados entre o computador de casa e a cloud (GitHub Actions / relatório diário).

O computador lê lojas que bloqueiam a cloud (Worten, Tommy oficial, Amazon). No fim de cada
leitura, `exportar` envia os preços recentes e os avisos já enviados para o ramo `dados` do
repositório GitHub (ficheiro casa.json). O ramo é substituído de cada vez (um só commit, sem
histórico), para o repositório não crescer.

Na cloud, `importar` vai buscar esse ficheiro antes de analisar: os preços entram na base de
dados (contam para "mesmo modelo noutras lojas", medianas e relatório) e os avisos entram no
histórico de avisos, para a cloud não repetir o que o computador já enviou.
"""
from __future__ import annotations

import base64
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import requests

API = "https://api.github.com"
RAMO = "dados"
FICHEIRO = "casa.json"


def _url_raw(repo: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/{RAMO}/{FICHEIRO}"


def exportar(db: sqlite3.Connection, cfg: dict, lojas: set[str] | None = None) -> bool:
    """Envia os preços das últimas 48 h (das lojas indicadas) e os avisos das últimas 48 h."""
    token, repo = cfg.get("github_token"), cfg.get("github_repo")
    if not token or not repo:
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
    cab = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    try:
        # Commit órfão com um só ficheiro, e o ramo passa a apontar para ele (substitui o anterior)
        blob = requests.post(f"{API}/repos/{repo}/git/blobs", headers=cab, timeout=60,
                             json={"content": base64.b64encode(conteudo.encode()).decode(), "encoding": "base64"})
        blob.raise_for_status()
        arvore = requests.post(f"{API}/repos/{repo}/git/trees", headers=cab, timeout=30,
                               json={"tree": [{"path": FICHEIRO, "mode": "100644", "type": "blob", "sha": blob.json()["sha"]}]})
        arvore.raise_for_status()
        commit = requests.post(f"{API}/repos/{repo}/git/commits", headers=cab, timeout=30,
                               json={"message": f"Dados do computador de casa ({dados['gerado']})",
                                     "tree": arvore.json()["sha"], "parents": []})
        commit.raise_for_status()
        sha = commit.json()["sha"]
        r = requests.patch(f"{API}/repos/{repo}/git/refs/heads/{RAMO}", headers=cab, timeout=30,
                           json={"sha": sha, "force": True})
        if r.status_code == 422:  # o ramo ainda não existe
            r = requests.post(f"{API}/repos/{repo}/git/refs", headers=cab, timeout=30,
                              json={"ref": f"refs/heads/{RAMO}", "sha": sha})
        r.raise_for_status()
        print(f"  Partilha: {len(precos)} preços e {len(alertas)} avisos enviados para a cloud.")
        return True
    except requests.RequestException as e:
        detalhe = getattr(getattr(e, "response", None), "text", "")[:200]
        print(f"[aviso] Partilha com a cloud falhou: {e} {detalhe}")
        return False


def importar(db: sqlite3.Connection, cfg: dict) -> int:
    """Junta à base de dados os preços e avisos que o computador de casa enviou."""
    repo = cfg.get("github_repo")
    if not repo or not cfg.get("importar_casa", True):
        return 0
    try:
        r = requests.get(_url_raw(repo), timeout=60)
        if r.status_code == 404:
            return 0
        r.raise_for_status()
        dados = r.json()
    except (requests.RequestException, ValueError) as e:
        print(f"[aviso] Não consegui ler os dados do computador de casa: {e}")
        return 0
    n = 0
    for url, loja, nome, ean, modelo, quando, preco, ref in dados.get("precos", []):
        db.execute("INSERT OR IGNORE INTO produtos(url, loja, criado) VALUES (?,?,?)", (url, loja, quando))
        db.execute("UPDATE produtos SET nome=?, ean=COALESCE(?, ean), modelo=COALESCE(?, modelo) WHERE url=?",
                   (nome, ean, modelo, url))
        if not db.execute("SELECT 1 FROM precos WHERE url=? AND quando=?", (url, quando)).fetchone():
            db.execute("INSERT INTO precos VALUES (?,?,?,?)", (url, quando, preco, ref))
            n += 1
    for url, quando, preco, motivo, nivel in dados.get("alertas", []):
        if not db.execute("SELECT 1 FROM alertas WHERE url=? AND quando=?", (url, quando)).fetchone():
            db.execute("INSERT INTO alertas(url, quando, preco, motivo, nivel) VALUES (?,?,?,?,?)",
                       (url, quando, preco, motivo, nivel))
    db.commit()
    if n:
        print(f"  Dados do computador de casa: {n} preços novos (enviados {dados.get('gerado', '?')}).", flush=True)
    return n
