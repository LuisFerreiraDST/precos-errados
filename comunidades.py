"""Comunidades de promoções: pessoas que publicam erros de preço assim que os veem.

Lê só os feeds RSS públicos (feitos para leitores automáticos), um pedido por site de
`intervalo_comunidades_min` em `intervalo_comunidades_min` minutos. Não abre as páginas dos sites
e, se um site recusar, salta-o. Apanha também lojas que a app não consegue ler (ex.: Amazon).

Avisa quando uma publicação nova:
  - fala em erro de preço .................................. toca
  - está a metade (ou menos) do preço normal do mesmo modelo  toca
  - bate com um desejo, ao preço-alvo ou abaixo ............. em silêncio
São publicações de outras pessoas: o preço não é confirmado pela app.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

FEEDS = {
    "Chollometro": "https://www.chollometro.com/rss/nuevos",
    "Blogdechollos": "https://www.blogdechollos.com/feed/",
}
CABECALHOS = {"User-Agent": "CacaPrecos/2.1 (leitor RSS pessoal)"}
_PEPPER = "{http://www.pepper.com/rss}merchant"

_ERRO = re.compile(r"\b(?:posible |possible |possivel |possível )?(?:error|errores|erro|erros|fallo|bug)\s+(?:de|del|en el|no|en)\s+(?:precio|preço|preco)s?\b"
                   r"|\bprecio\s+(?:err[oó]neo|equivocado|mal puesto)\b|\bpreço\s+errado\b|\bprice error\b|\bpricing error\b|\btarifa error\b", re.I)
_NEGA = re.compile(r"\b(?:no|n[aã]o|sin|ni)\s+(?:es|parece|[eé]|hay|ser[aá])?\s*(?:un|um|ning[uú]n)?\s*$", re.I)
_PRECO = re.compile(r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s*(?:€|euros?\b)(?!\s*(?:menos|de descuento|de dto|dto))", re.I)


def preco_de(texto: str) -> float | None:
    m = _PRECO.search(texto or "")
    if not m:
        return None
    t = m.group(1)
    if "," in t or re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "").replace(",", ".")
    return float(t)


def fala_em_erro(texto: str) -> bool:
    return any(not _NEGA.search(texto[max(0, m.start() - 30):m.start()]) for m in _ERRO.finditer(texto or ""))


def ler(xml: str | bytes, site: str) -> list[dict]:
    out = []
    for it in ET.fromstring(xml).iter("item"):
        titulo = html.unescape((it.findtext("title") or "").strip())
        desc = html.unescape(re.sub(r"<[^>]+>", " ", it.findtext("description") or ""))
        url = (it.findtext("link") or "").strip()
        if not titulo or not url.startswith("https://"):
            continue
        m = it.find(_PEPPER)
        try:
            quando = parsedate_to_datetime(it.findtext("pubDate") or "")
            if quando.tzinfo is None:
                quando = quando.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            quando = None
        out.append({"site": site, "titulo": titulo, "descricao": desc, "url": url, "quando": quando,
                    "loja": (m.get("name") if m is not None else None) or "",
                    "preco": preco_de(m.get("price")) if m is not None and m.get("price") else preco_de(titulo)})
    return out


def _normal_do_modelo(db, titulo: str) -> float | None:
    """Mediana dos últimos 30 dias do mesmo modelo, nas lojas que a app lê."""
    from modelos import chave_modelo
    chave = chave_modelo(titulo)
    if not chave:
        return None
    dia = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
    r = db.execute("SELECT AVG(mediana) FROM estatisticas WHERE tipo='modelo' AND chave=? AND dia>=? AND lojas>=2", (chave, dia)).fetchone()
    return r[0] if r else None


def avaliar(p: dict, desejos: list, normal: float | None) -> tuple[str, str] | None:
    """(nível, motivo) ou None."""
    from desejos import _ACESSORIOS
    if re.search(r"\b(expirad[oa]|agotad[oa]|caducad[oa])\b", p["titulo"], re.I):
        return None
    if fala_em_erro(p["titulo"]) or fala_em_erro(p["descricao"][:1500]):
        return "erro", "quem publicou diz que é um erro de preço"
    if not p["preco"]:
        return None
    if normal and p["preco"] <= normal * 0.5 and not _ACESSORIOS.search(p["titulo"]):
        return "erro", f"metade ou menos do preço normal deste modelo (~{normal:.0f} €)"
    loja = re.sub(r"\W+", "", p["loja"].lower())
    for d in desejos:
        if d.preco_minimo <= p["preco"] <= d.alvo and d.reconhece(loja, p["titulo"]):
            return "alvo", f"desejo: {d.nome} (alvo ≤ {d.alvo:.2f} €)"
    return None


def verificar(db, cfg: dict) -> dict:
    """Lê os feeds e avisa das publicações novas. Devolve {lidas, novas, avisos, falhas}."""
    from dados import DADOS
    from desejos import alvos_rapidos, carregar
    from notificar import _enviar_texto

    res = {"lidas": 0, "novas": 0, "avisos": 0, "falhas": []}
    db.execute("CREATE TABLE IF NOT EXISTS comunidades (url TEXT PRIMARY KEY, quando TEXT, titulo TEXT, preco REAL, nivel TEXT)")
    posts = []
    for site, url in FEEDS.items():
        try:
            r = requests.get(url, headers=CABECALHOS, timeout=20)
            if not r.ok:
                raise ValueError(f"HTTP {r.status_code}")
            posts += ler(r.content, site)
        except (requests.RequestException, ET.ParseError, ValueError) as e:
            res["falhas"].append(f"{site}: {str(e)[:80]}")
    res["lidas"] = len(posts)
    agora = datetime.now(timezone.utc)
    novos = [p for p in posts if not db.execute("SELECT 1 FROM comunidades WHERE url=?", (p["url"],)).fetchone()]
    res["novas"] = len(novos)
    if not novos:
        return res
    desejos = carregar(DADOS / "desejos.toml")
    alvos_rapidos(db, desejos, cfg)
    excluir = re.compile(cfg["excluir_produtos"], re.I) if cfg.get("excluir_produtos") else None
    for p in novos:
        recente = p["quando"] is None or agora - p["quando"] <= timedelta(hours=6)
        v = None
        if recente and not (excluir and excluir.search(p["titulo"])):
            v = avaliar(p, desejos, _normal_do_modelo(db, p["titulo"]))
        db.execute("INSERT OR IGNORE INTO comunidades VALUES (?,?,?,?,?)",
                   (p["url"], agora.isoformat(timespec="seconds"), p["titulo"], p["preco"], v[0] if v else None))
        db.commit()  # antes de enviar: um aviso nunca sai duas vezes
        if v:
            _enviar_texto(formatar(p, *v), cfg, "Comunidade", p["url"], prioridade="high" if v[0] == "erro" else "default",
                          botoes=[[{"text": "👥 Ver a publicação", "url": p["url"]}]])
            res["avisos"] += 1
    db.execute("DELETE FROM comunidades WHERE quando<?", ((agora - timedelta(days=60)).isoformat(),))
    db.commit()
    return res


def formatar(p: dict, nivel: str, motivo: str) -> str:
    linhas = [("🚨👥 Possível erro de preço" if nivel == "erro" else "🎯👥 Desejo visto") + f" ({p['site']})", p["titulo"][:200]]
    detalhe = " · ".join(x for x in (f"{p['preco']:.2f} €" if p["preco"] else "", p["loja"]) if x)
    if detalhe:
        linhas.append(detalhe)
    linhas += [f"Motivo: {motivo}", "❔ Publicado por outra pessoa: confirme o preço, o cupão e se envia para Portugal.", p["url"]]
    return "\n".join(linhas)
