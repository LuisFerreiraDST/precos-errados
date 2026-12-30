"""
Campanhas (Black Friday, saldos, Prime Day): quando muita coisa desce ao mesmo tempo,
descontos de 50-60 % passam a ser normais e encheriam o Telegram.

Uma loja está "em campanha" se:
- nesta ou numa leitura dos últimos `campanha_dias` dias, pelo menos
  `campanha_fracao_descidas` dos seus produtos (já com histórico) desceu 15 % ou mais
  de uma leitura para a outra; ou
- a data está num dos `campanha_periodos` do config (todas as lojas).

Em campanha, as promoções precisam de mais `campanha_extra_pontuacao` pontos de nota e
um "possível erro" precisa de nota >= `campanha_erro_minimo` (senão passa a promoção).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


def periodo_de_calendario(cfg: dict, hoje: date | None = None) -> bool:
    hoje = hoje or datetime.now().date()
    md = (hoje.month, hoje.day)
    for p in cfg.get("campanha_periodos") or []:
        try:
            a, b = p.split(":")
            ini = tuple(int(x) for x in a.split("-"))
            fim = tuple(int(x) for x in b.split("-"))
        except ValueError:
            continue
        if (ini <= md <= fim) if ini <= fim else (md >= ini or md <= fim):
            return True
    return False


def lojas_em_campanha(db, cfg: dict) -> set[str]:
    """Lojas com campanha detetada nos últimos dias. '*' = todas (período de calendário)."""
    desde = (datetime.now(timezone.utc) - timedelta(days=cfg.get("campanha_dias", 3))).date().isoformat()
    lojas = {r[0] for r in db.execute("SELECT DISTINCT loja FROM campanhas WHERE dia>=?", (desde,))}
    if periodo_de_calendario(cfg):
        lojas.add("*")
    return lojas


def em_campanha(loja: str, lojas: set[str]) -> bool:
    return "*" in lojas or loja in lojas


def registar_descidas(db, cfg: dict, stats: dict) -> list[str]:
    """Grava as lojas onde muitos produtos desceram nesta leitura. Devolve as novas."""
    dia = datetime.now(timezone.utc).date().isoformat()
    novas = []
    for loja, (n, desceram) in stats.items():
        if n >= cfg.get("campanha_min_produtos", 40) and desceram / n >= cfg.get("campanha_fracao_descidas", 0.20):
            ja = db.execute("SELECT 1 FROM campanhas WHERE loja=? AND dia=?", (loja, dia)).fetchone()
            db.execute("INSERT OR REPLACE INTO campanhas VALUES (?,?,?,?)", (loja, dia, desceram / n, n))
            if not ja:
                novas.append(loja)
            print(f"  Campanha detetada: {loja} ({desceram} de {n} produtos desceram 15 % ou mais)", flush=True)
    db.commit()
    return novas


def ajustar(alerta, lojas: set[str], cfg: dict) -> bool:
    """Aplica as regras de campanha a um aviso. Devolve False se deve ser descartado."""
    if not em_campanha(alerta.produto.loja, lojas) or alerta.nivel == "alvo":
        return True
    nota = alerta.pontuacao or 0
    if alerta.nivel == "erro" and nota < cfg.get("campanha_erro_minimo", 75):
        alerta.nivel = "promocao"
        alerta.razoes = ["loja em campanha: descontos grandes são normais agora"] + list(alerta.razoes or [])
    if alerta.nivel == "promocao":
        return nota >= cfg.get("pontuacao_minima_promocao", 35) + cfg.get("campanha_extra_pontuacao", 15)
    return True
