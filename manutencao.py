"""Tarefas periódicas: resumo semanal no Telegram e cópia de segurança diária."""
from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

PASTA = Path(__file__).resolve().parent
from dados import DADOS  # noqa: E402


def _feito(db, chave: str) -> bool:
    return db.execute("SELECT 1 FROM tarefas_feitas WHERE chave=?", (chave,)).fetchone() is not None


def _marcar(db, chave: str) -> None:
    db.execute("INSERT OR REPLACE INTO tarefas_feitas VALUES (?,?)", (chave, datetime.now(timezone.utc).isoformat()))
    db.commit()


# ------------------------------------------------------------------ resumo semanal
def dados_semana(db, cfg: dict) -> dict:
    """Maiores descidas da semana, melhores notas e desejos mais perto do alvo."""
    desde = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    antes = (datetime.now(timezone.utc) - timedelta(days=37)).isoformat()
    # Descida face à mediana do mês anterior, para produtos lidos esta semana
    linhas = db.execute(
        """WITH agora AS (
             SELECT url, MIN(preco) AS minimo FROM precos WHERE quando>=? GROUP BY url),
           antes AS (
             SELECT url, AVG(preco) AS media, COUNT(*) AS n FROM precos WHERE quando<? AND quando>=? GROUP BY url)
           SELECT p.nome, p.loja, p.url, a.minimo, b.media FROM agora a JOIN antes b ON a.url=b.url
           JOIN produtos p ON p.url=a.url
           WHERE b.n>=2 AND a.minimo < b.media*0.85 AND p.url NOT IN (SELECT url FROM ignorados)
           ORDER BY (b.media-a.minimo)/b.media DESC LIMIT 8""",
        (desde, desde, antes),
    ).fetchall()
    descidas = [dict(nome=n, loja=l, url=u, preco=m, antes=b, desc=1 - m / b) for n, l, u, m, b in linhas]
    melhores = [dict(nome=n, loja=l, url=u, preco=pr, nota=s, nivel=nv) for n, l, u, pr, s, nv in db.execute(
        """SELECT p.nome, p.loja, a.url, a.preco, a.pontuacao, a.nivel FROM alertas a JOIN produtos p ON p.url=a.url
           WHERE a.quando>=? AND a.pontuacao IS NOT NULL AND COALESCE(a.confirmado,'')<>'diferente'
             AND a.url NOT IN (SELECT url FROM ignorados)
           ORDER BY a.pontuacao DESC LIMIT 5""", (desde,))]
    n_erros, n_promo, n_alvo = db.execute(
        """SELECT SUM(nivel='erro'), SUM(nivel='promocao'), SUM(nivel='alvo') FROM alertas WHERE quando>=?""", (desde,)
    ).fetchone()
    desejos = []
    try:
        from desejos import calcular_alvos, carregar

        lista = carregar(DADOS / "desejos.toml")
        calcular_alvos(db, lista, cfg)
        dia7 = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
        for d in lista:
            melhor = None
            for nome, loja, url, preco in db.execute(
                """SELECT p.nome, p.loja, p.url, pc.preco FROM produtos p JOIN precos pc ON pc.url=p.url
                   WHERE p.ativo=1 AND pc.quando>=? AND pc.quando=(SELECT MAX(quando) FROM precos WHERE url=p.url)""", (dia7,)):
                if nome and d.reconhece(loja, nome) and (melhor is None or preco < melhor[3]):
                    melhor = (nome, loja, url, preco)
            if melhor:
                desejos.append(dict(desejo=d.nome, alvo=d.alvo, nome=melhor[0], loja=melhor[1], url=melhor[2],
                                    preco=melhor[3], falta=melhor[3] / d.alvo - 1))
        desejos.sort(key=lambda x: x["falta"])
    except Exception as e:  # o resumo não deve falhar por causa dos desejos
        print(f"[aviso] resumo semanal sem desejos: {e}")
    return dict(descidas=descidas, melhores=melhores, desejos=desejos[:5],
                erros=n_erros or 0, promocoes=n_promo or 0, alvos=n_alvo or 0)


def resumo_semanal(db, cfg: dict, forcar: bool = False) -> bool:
    if not cfg.get("resumo_semanal", True) and not forcar:
        return False
    local = datetime.now().astimezone()
    ano, semana, _ = local.isocalendar()
    chave = f"semanal-{ano}-{semana:02d}"
    if not forcar:
        if local.weekday() != cfg.get("dia_resumo_semanal", 6) or local.hour < cfg.get("hora_resumo_semanal", 18):
            return False
        if _feito(db, chave):
            return False
    from notificar import enviar_resumo_semanal

    ok = enviar_resumo_semanal(dados_semana(db, cfg), cfg)
    if ok or not forcar:
        _marcar(db, chave)
    return ok


# ---------------------------------------------------------------- cópia de segurança
def pasta_copias(cfg: dict) -> Path:
    if cfg.get("pasta_copias"):
        return Path(os.path.expandvars(os.path.expanduser(cfg["pasta_copias"])))
    one = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer")
    if one and Path(one).is_dir():
        return Path(one) / "Caça-Preços (cópias)"
    return DADOS / "copias"


def copia_seguranca(db: sqlite3.Connection, cfg: dict, forcar: bool = False) -> Path | None:
    """Uma vez por dia: copia a base de dados (de forma segura, mesmo a meio de uma escrita)
    e as listas (desejos, categorias, definições). Ficam as últimas `copias_a_guardar`."""
    if not cfg.get("copias_seguranca", True) and not forcar:
        return None
    dia = datetime.now().strftime("%Y-%m-%d")
    chave = f"copia-{dia}"
    if not forcar and _feito(db, chave):
        return None
    base = pasta_copias(cfg)
    destino = base / dia
    try:
        destino.mkdir(parents=True, exist_ok=True)
        alvo = sqlite3.connect(destino / "precos.db")
        with alvo:
            db.backup(alvo)
        alvo.close()
        for origem in (DADOS / "desejos.toml", DADOS / "config.toml", PASTA / "categorias.toml"):
            if origem.exists():
                shutil.copy2(origem, destino / origem.name)
        guardar = max(1, int(cfg.get("copias_a_guardar", 14)))
        antigas = sorted(p for p in base.iterdir() if p.is_dir() and len(p.name) == 10 and p.name[4] == "-")
        for velha in antigas[:-guardar]:
            shutil.rmtree(velha, ignore_errors=True)
    except OSError as e:
        print(f"[aviso] cópia de segurança falhou: {e}")
        return None
    _marcar(db, chave)
    print(f"  Cópia de segurança: {destino}", flush=True)
    return destino


def ultima_copia(cfg: dict) -> dict:
    base = pasta_copias(cfg)
    try:
        copias = sorted(p.name for p in base.iterdir() if p.is_dir() and len(p.name) == 10)
    except OSError:
        copias = []
    return {"pasta": str(base), "ultima": copias[-1] if copias else None, "total": len(copias)}
