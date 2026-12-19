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
def produtos_globaldata(h: str, loja: str = "globaldata") -> list[Produto]:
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
                    loja=loja,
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


# ------------------------------------------------------------------------ LDLC España
_JS_LDLC = r"""
() => [...document.querySelectorAll('li.pdt-item')].map(li => {
  const a = li.querySelector('h3 a');
  const p = li.querySelector('.basket .price .price') || li.querySelector('.basket .price');
  return {
    url: a ? a.getAttribute('href') : null,
    nome: a ? a.textContent.trim() : '',
    preco: p ? p.textContent.replace(/\s+/g, '') : '',
    esgotado: /agotado|sin stock|no disponible/i.test((li.querySelector('.stocks') || {}).textContent || ''),
  };
})
"""


def listar_ldlc(nav, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    """LDLC (envia para Portugal), 48 produtos por página. A 1.ª página traz um
    JSON-LD ItemList igual ao da Globaldata; nas seguintes (.../paginaN/) os
    preços só aparecem no browser."""
    s = _sessao()
    s.headers["Accept-Language"] = "es-ES,es;q=0.9"
    base = url.split("?")[0].rstrip("/") + "/"
    r = _get(s, url)
    if r.status_code >= 400:
        print(f"  [ldlc] {r.url} -> HTTP {r.status_code}")
        return
    vistos: set[str] = set()
    for p in produtos_globaldata(r.text, "ldlc"):
        vistos.add(p.url)
        yield p
    if not vistos or nav is None:
        return
    from listagens import abrir
    for n in range(2, max_paginas + 1):
        time.sleep(pausa + random.uniform(0, 1))
        resp = abrir(nav.pagina, f"{base}pagina{n}/")
        if resp and resp.status >= 400:
            return
        try:
            nav.pagina.wait_for_function(
                "() => [...document.querySelectorAll('li.pdt-item .basket .price')].some(e => e.textContent.trim())",
                timeout=20000,
            )
        except Exception:
            return
        novos = 0
        for c in nav.pagina.evaluate(_JS_LDLC):
            if not c["url"] or not c["preco"]:
                continue
            u = urljoin("https://www.ldlc.com", c["url"]).split("?")[0]
            if u in vistos:
                continue
            try:
                preco = _num(c["preco"].replace("€", ",").rstrip(","))
            except ValueError:
                continue
            vistos.add(u)
            novos += 1
            yield Produto(loja="ldlc", url=u, nome=htmllib.unescape(c["nome"]), preco=preco, disponivel=not c["esgotado"])
        if novos == 0:
            return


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


# --------------------------------------------------------------------------- Tek4life
def produtos_tek4life(h: str) -> list[Produto]:
    """Shopify: cada cartão tem o link (/products/...), o nome, o preço de saldo,
    o PVP da loja e o PVPr (recomendado pelo fabricante)."""
    produtos = []
    for bloco in h.split('class="product-card__link"')[1:]:
        bloco = bloco[:30000]
        lnk = re.search(r'href="\s*(/products/[a-z0-9-]+)', bloco) or re.search(r'href="\s*(/products/[a-z0-9-]+)', h)
        nome = re.search(r'<span class="visually-hidden">\s*([^<]+?)\s*</span>', bloco)
        preco = re.search(r'<span class="price">\s*<span class="money">(.*?)</span>\s*</span>', bloco, re.S)
        if not lnk or not nome or not preco:
            continue
        try:
            valor = _num(re.sub(r"<[^>]+>", "", preco.group(1)))
        except ValueError:
            continue
        ref = None
        loja = re.search(r'class="price-loja-number">\s*([^<]+)<', bloco)
        pvpr = re.search(r'data-unit-price-pvpr="(\d+)"', bloco)
        try:
            if loja:
                ref = _num(loja.group(1))
            elif pvpr:
                ref = int(pvpr.group(1)) / 100
        except ValueError:
            ref = None
        esgotado = re.search(r"esgotado|sold out|indispon[ií]vel", bloco, re.I) is not None
        produtos.append(
            Produto(
                loja="tek4life",
                url=urljoin("https://www.tek4life.pt", lnk.group(1)),
                nome=htmllib.unescape(nome.group(1)).strip(),
                preco=valor,
                preco_referencia=ref if ref and ref > valor else None,
                disponivel=not esgotado,
            )
        )
    return produtos


def listar_tek4life(url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    s = _sessao()
    vistos: set[str] = set()
    for n in range(1, max_paginas + 1):
        r = _get(s, url if n == 1 else _com_parametro(url, page=n))
        if r.status_code >= 400:
            print(f"  [tek4life] {r.url} -> HTTP {r.status_code}")
            return
        novos = [p for p in produtos_tek4life(r.text) if p.url not in vistos]
        if not novos:
            return
        for p in novos:
            vistos.add(p.url)
            yield p
        time.sleep(pausa + random.uniform(0, 1))
