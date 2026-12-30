"""
Histórico longo: um resumo por dia de cada produto (mínimo, máximo e último preço),
guardado durante 400 dias. As leituras completas continuam a ser apagadas ao fim de
`dias_historico` (60), mas este resumo fica e serve para:

- saber se um preço é o mais baixo dos últimos 12 meses;
- avisar quando o produto já esteve mais barato noutra altura do ano;
- "há um ano, nesta altura, esteve a X €": épocas em que costuma baixar (Black Friday, saldos…).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro",
          "outubro", "novembro", "dezembro"]


def criar(db) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS precos_dia (
                    url TEXT, dia TEXT, minimo REAL, maximo REAL, ultimo REAL, PRIMARY KEY (url, dia))""")
    if not db.execute("SELECT 1 FROM precos_dia LIMIT 1").fetchone():
        # 1.ª vez: aproveita as leituras que ainda existem
        db.execute("""INSERT OR IGNORE INTO precos_dia
                      SELECT url, substr(quando, 1, 10), MIN(preco), MAX(preco), MIN(preco)
                      FROM precos GROUP BY url, substr(quando, 1, 10)""")


def guardar(db, url: str, preco: float) -> None:
    dia = datetime.now(timezone.utc).date().isoformat()
    db.execute("""INSERT INTO precos_dia VALUES (?,?,?,?,?)
                  ON CONFLICT(url, dia) DO UPDATE SET minimo=MIN(minimo, excluded.minimo),
                      maximo=MAX(maximo, excluded.maximo), ultimo=excluded.ultimo""", (url, dia, preco, preco, preco))


def limpar(db, dias: int = 400) -> None:
    db.execute("DELETE FROM precos_dia WHERE dia < ?", ((datetime.now(timezone.utc) - timedelta(days=dias)).date().isoformat(),))


def resumo_ano(db, url: str) -> dict:
    hoje = datetime.now(timezone.utc).date()
    antes = db.execute("""SELECT minimo, dia FROM precos_dia WHERE url=? AND dia>=? AND dia<?
                          ORDER BY minimo, dia LIMIT 1""",
                       (url, (hoje - timedelta(days=365)).isoformat(), hoje.isoformat())).fetchone()
    n = db.execute("SELECT COUNT(*) FROM precos_dia WHERE url=? AND dia<?", (url, hoje.isoformat())).fetchone()[0]
    passado = db.execute("""SELECT MIN(minimo) FROM precos_dia WHERE url=? AND dia BETWEEN ? AND ?""",
                         (url, (hoje - timedelta(days=375)).isoformat(), (hoje - timedelta(days=355)).isoformat())).fetchone()[0]
    return {"minimo": antes[0] if antes else None, "dia_minimo": antes[1] if antes else None, "dias": n,
            "ano_passado": passado}


def ajustar(alerta, r: dict, dias_minimos: int = 30) -> None:
    """Afina a nota e as razões de um aviso com o histórico de 12 meses."""
    if alerta.pontuacao is None or alerta.nivel == "alvo":
        return
    preco = alerta.produto.preco
    razoes = alerta.razoes = list(alerta.razoes or [])
    m, dia = r.get("minimo"), r.get("dia_minimo")
    if m and r.get("dias", 0) >= dias_minimos:
        d = datetime.fromisoformat(dia)
        quando = f"{d.day} de {_MESES[d.month - 1]}"
        if preco < m * 0.98:
            alerta.pontuacao = min(100, alerta.pontuacao + 8)
            razoes.insert(0, f"o preço mais baixo dos últimos 12 meses (antes: {m:.2f} € a {quando})")
        elif preco > m * 1.02 and (datetime.now(timezone.utc).date() - d.date()).days > 60:
            alerta.pontuacao = max(0, alerta.pontuacao - 6)
            razoes.append(f"já esteve mais barato: {m:.2f} € a {quando}")
    p = r.get("ano_passado")
    if p and p < preco * 0.95:
        razoes.append(f"há um ano, nesta altura, esteve a {p:.2f} €: costuma baixar nesta época")
