"""
Lojas de informática lidas sem browser.

- Globaldata: cada página de categoria traz em JSON-LD (ItemList) 40 produtos
  com nome, preço e stock. Paginação com ?page=N.
- Castro Electrónica: cartões de produto no HTML, com preço atual (price-web) e
  preço anterior (price-last). Paginação com /page/N. O robots.txt pede 5 s
  entre pedidos.
"""
from __future__ import annotations

import html as htmllib
import json
import random
import re
import time
from typing import Iterator
from urllib.parse import urljoin

import requests

from lojas import Produto, _num
from moda import USER_AGENT, _com_parametro, _get, _json_ld


def _sessao() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "pt-PT,pt;q=0.9"})
    return s


# ------------------------------------------------------------------------- Globaldata
def produtos_globaldata(h: str) -> list[Produto]:
    produtos = []
    for item in _json_ld(h):
        if item.get("@type") != "ItemList":
            continue
        for e in item.get("itemListElement", []):
            p = e.get("item") or {}
            oferta = p.get("offers") or {}
            if isinstance(oferta, list):
                oferta = oferta[0] if oferta else {}
            if oferta.get("price") in (None, "") or not p.get("url"):
                continue
            produtos.append(
                Produto(
                    loja="globaldata",
                    url=p["url"].split("?")[0],
                    nome=htmllib.unescape(p.get("name", "")).strip(),
                    preco=float(oferta["price"]),
                    # LimitedAvailability / PreOrder também se podem comprar; só exclui esgotados
                    disponivel=not re.search(r"OutOfStock|Discontinued|SoldOut", str(oferta.get("availability", ""))),
                )
            )
    return produtos


def listar_globaldata(url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    s = _sessao()
    vistos: set[str] = set()
    for n in range(1, max_paginas + 1):
        r = _get(s, url if n == 1 else _com_parametro(url, page=n))
        if r.status_code >= 400:
            print(f"  [globaldata] {r.url} -> HTTP {r.status_code}")
            return
        novos = [p for p in produtos_globaldata(r.text) if p.url not in vistos]
        if not novos:
            return
        for p in novos:
            vistos.add(p.url)
            yield p
        time.sleep(pausa + random.uniform(0, 1))


# ----------------------------------------------------------------- Castro Electrónica
def produtos_castro(h: str) -> list[Produto]:
    produtos = []
    for bloco in h.split('class="prod-list-bottom"')[1:]:
        bloco = bloco[:4000]
        m = re.search(r'class="prod-list-nome">\s*<a href="([^"]+)">([^<]+)</a>', bloco)
        atual = re.search(r'class="price-web[^"]*">\s*(?:<span class="price-web[^"]*">)?\s*([\d.,]+)', bloco)
        if not m or not atual or "{{" in m.group(2):
            continue
        anterior = re.search(r'class="price-last">\s*<span>\s*([\d.,]+)', bloco) or re.search(
            r'class="price-store">\s*Loja:\s*([\d.,]+)', bloco
        )
        preco = _num(atual.group(1))
        ref = _num(anterior.group(1)) if anterior else None
        produtos.append(
            Produto(
                loja="castro",
                url=urljoin("https://www.castroelectronica.pt", m.group(1)),
                nome=htmllib.unescape(m.group(2)).strip(),
                preco=preco,
                preco_referencia=ref if ref and ref > preco else None,
            )
        )
    return produtos


def listar_castro(url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    s = _sessao()
    pausa = max(pausa, 5.0)  # robots.txt: Crawl-delay 5
    vistos: set[str] = set()
    base = url.rstrip("/")
    for n in range(1, max_paginas + 1):
        r = _get(s, base if n == 1 else f"{base}/page/{n}")
        if r.status_code >= 400:
            print(f"  [castro] {r.url} -> HTTP {r.status_code}")
            return
        novos = [p for p in produtos_castro(r.text) if p.url not in vistos]
        if not novos:
            return
        for p in novos:
            vistos.add(p.url)
            yield p
        time.sleep(pausa + random.uniform(0, 1))


# ----------------------------------------------------------------------------- Auchan
def produtos_auchan(h: str) -> list[Produto]:
    """Cada cartão tem data-gtm (nome, preço) e data-urls (URL do produto) em JSON."""
    produtos = []
    for bloco in h.split('class="product-tile auc-product-tile')[1:]:
        cab = bloco[:6000]
        gtm = re.search(r'data-gtm="([^"]+)"', cab)
        urls = re.search(r'data-urls="([^"]+)"', cab)
        if not gtm or not urls:
            continue
        try:
            g = json.loads(htmllib.unescape(gtm.group(1)))
            u = json.loads(htmllib.unescape(urls.group(1)))
            preco = float(g["price"])
        except (ValueError, KeyError, TypeError):
            continue
        url = u.get("absoluteProductUrl") or urljoin("https://www.auchan.pt", u.get("productUrl", ""))
        produtos.append(
            Produto(loja="auchan", url=url.split("?")[0], nome=htmllib.unescape(g.get("name", "")).strip(), preco=preco)
        )
    return produtos


def listar_auchan(url: str, max_paginas: int, pausa: float, por_pagina: int = 24) -> Iterator[Produto]:
    s = _sessao()
    vistos: set[str] = set()
    for n in range(max_paginas):
        alvo = url if n == 0 else _com_parametro(url, start=n * por_pagina, sz=por_pagina)
        r = _get(s, alvo)
        if r.status_code >= 400:
            print(f"  [auchan] {alvo} -> HTTP {r.status_code}")
            return
        novos = [p for p in produtos_auchan(r.text) if p.url not in vistos]
        if not novos:
            return
        for p in novos:
            vistos.add(p.url)
            yield p
        time.sleep(pausa + random.uniform(0, 1))
