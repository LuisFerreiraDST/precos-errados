"""
Lojas de moda (e Amazon Espanha).

- Urban Project: as listagens trazem os URLs em JSON-LD e cada página de produto
  traz todas as variantes (cor/tamanho) com preço, preço riscado e stock.
  Não precisa de browser.
- Tommy Hilfiger (pt.tommy.com): listagem lida no browser; cada cartão mostra
  preço, preço riscado e o "preço mais baixo dos últimos 30 dias".
- Amazon Espanha: páginas de pesquisa lidas no browser, devagar. Se a Amazon
  responder com bloqueio ou CAPTCHA, a varredura dessa categoria pára (não se
  tenta contornar).
"""
from __future__ import annotations

import json
import random
import re
import time
from typing import Iterator
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests

from lojas import Produto, _num

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"


def _com_parametro(url: str, **params) -> str:
    partes = urlparse(url)
    q = dict(parse_qsl(partes.query, keep_blank_values=True))
    q.update({k: str(v) for k, v in params.items()})
    return urlunparse(partes._replace(query=urlencode(q)))


def _json_ld(h: str):
    for bloco in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S):
        try:
            dados = json.loads(bloco)
        except json.JSONDecodeError:
            continue
        for item in dados if isinstance(dados, list) else [dados]:
            if isinstance(item, dict):
                yield item


# ---------------------------------------------------------------------- Urban Project
def genero_pelo_url(url: str) -> str | None:
    """Urban Project: /pt/masculino/... ou /pt/feminino/...; Tommy: mens-... ou womens-..."""
    u = url.lower()
    if "/masculino/" in u or re.search(r"/mens[-/]|/men[-/]|/men$", u):
        return "homem"
    if "/feminino/" in u or re.search(r"/womens[-/]|/women[-/]|/women$", u):
        return "mulher"
    return None


def genero_pelo_nome(nome: str) -> str | None:
    """Amazon Espanha: 'para hombre' / 'para mujer' no título."""
    n = nome.lower()
    h = re.search(r"\b(hombre|homem|men|man)\b", n)
    m = re.search(r"\b(mujer|mulher|women|woman|señora|senhora)\b", n)
    if h and not m:
        return "homem"
    if m and not h:
        return "mulher"
    return None


def variantes_urbanproject(url: str, h: str) -> list[Produto]:
    """Uma entrada por variante (cor/tamanho) a partir do JSON-LD ProductGroup."""
    produtos: list[Produto] = []
    for item in _json_ld(h):
        tipo = str(item.get("@type"))
        variantes = item.get("hasVariant") if "ProductGroup" in tipo else ([item] if tipo == "Product" else None)
        if not variantes:
            continue
        for v in variantes:
            oferta = v.get("offers") or {}
            if isinstance(oferta, list):
                oferta = oferta[0] if oferta else {}
            if oferta.get("price") is None:
                continue
            ref = None
            for spec in oferta.get("priceSpecification") or []:
                if "Strikethrough" in str(spec.get("priceType")):
                    ref = float(spec["price"])
            produtos.append(
                Produto(
                    loja="urbanproject",
                    url=f"{url}#{v.get('sku') or v.get('gtin') or v.get('size')}",
                    nome=v.get("name") or item.get("name", ""),
                    preco=float(oferta["price"]),
                    preco_referencia=ref if ref and ref > float(oferta["price"]) else None,
                    ean=v.get("gtin") or v.get("gtin13"),
                    disponivel="InStock" in str(oferta.get("availability", "")),
                    tamanho=str(v.get("size") or "") or None,
                    genero=genero_pelo_url(url),
                )
            )
    return produtos


def _get(sessao: requests.Session, url: str, tentativas: int = 3) -> requests.Response:
    """GET com novas tentativas para falhas de rede passageiras."""
    for i in range(tentativas):
        try:
            r = sessao.get(url, timeout=30)
            if r.status_code < 500:
                return r
        except requests.RequestException:
            if i == tentativas - 1:
                raise
        time.sleep(5 * (i + 1))
    r.raise_for_status()
    return r


def listar_urbanproject(url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    sessao = requests.Session()
    sessao.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "pt-PT,pt;q=0.9"})
    pausa = max(pausa / 2, 1.0)  # o robots.txt pede pelo menos 1 s entre pedidos
    vistos: set[str] = set()
    for n in range(1, max_paginas + 1):
        h = _get(sessao, url if n == 1 else _com_parametro(url, page=n)).text
        urls = []
        for item in _json_ld(h):
            if item.get("@type") == "ItemList":
                urls += [e.get("url") for e in item.get("itemListElement", []) if e.get("url")]
        novos = [u for u in urls if u not in vistos]
        if not novos:
            return
        for u in novos:
            vistos.add(u)
            time.sleep(pausa + random.uniform(0, 0.5))
            try:
                r = _get(sessao, u)
                r.raise_for_status()
            except requests.RequestException as e:
                print(f"  [urbanproject] {u}: {e}")
                continue
            yield from variantes_urbanproject(u, r.text)
        time.sleep(pausa)


# --------------------------------------------------------------------- Tommy Hilfiger
_JS_TOMMY = r"""
() => [...document.querySelectorAll('li[data-testid="ProductGridLayout-item-GridItem"]')].map(li => {
  const a = li.querySelector('a[href]');
  const t = (sel) => { const e = li.querySelector(sel); return e ? e.textContent.trim() : null; };
  return {
    url: a ? a.getAttribute('href') : null,
    nome: t('[data-testid="productTileHeading-typography-h4"]') || t('h4'),
    preco: t('[data-testid="PriceText"]'),
    riscado: t('[data-testid="WasPriceText"]'),
    minimo30: t('[data-testid="PLPPriceHistory-Component"]'),
  };
})
"""


def _num_tommy(txt: str | None) -> float | None:
    """'€149.00' / '€1,149.00' -> float (a Tommy usa ponto decimal)."""
    if not txt:
        return None
    txt = txt.replace("\xa0", "")
    m = re.search(r"€\s*(\d[\d,]*(?:\.\d{2})?)", txt) or re.search(r"(\d[\d,]*\.\d{2})", txt)
    return float(m.group(1).replace(",", "")) if m else None


def listar_tommy(nav, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    vistos: set[str] = set()
    for n in range(1, max_paginas + 1):
        alvo = url if n == 1 else _com_parametro(url, page=n)
        resp = abrir(nav.pagina, alvo)
        if resp and resp.status >= 400:
            print(f"  [tommy] {alvo} -> HTTP {resp.status}")
            return
        try:
            nav.pagina.wait_for_selector('[data-testid="PriceText"]', timeout=20000)
        except Exception:
            return
        nav.pagina.wait_for_timeout(1500)
        novos = 0
        for c in nav.pagina.evaluate(_JS_TOMMY):
            preco = _num_tommy(c["preco"])
            if not c["url"] or preco is None or c["url"] in vistos:
                continue
            vistos.add(c["url"])
            novos += 1
            ref = _num_tommy(c["riscado"])
            minimo = _num_tommy(c["minimo30"])
            yield Produto(
                loja="tommy",
                genero=genero_pelo_url(url),
                url=urljoin("https://pt.tommy.com", c["url"]),
                nome=c["nome"] or "",
                preco=preco,
                preco_referencia=ref if ref and ref > preco else None,
                nota=(f"Preço mais baixo dos últimos 30 dias: {minimo:.2f} €. " if minimo else "")
                + "Tamanhos não verificados: confirme se há o seu.",
            )
        if novos == 0:
            return
        nav.pagina.wait_for_timeout(int((pausa + random.uniform(0, 1.5)) * 1000))


# --------------------------------------------------------------------- Amazon Espanha
_JS_AMAZON = r"""
() => [...document.querySelectorAll('div[data-component-type="s-search-result"][data-asin]')].map(d => {
  const t = (sel) => { const e = d.querySelector(sel); return e ? e.textContent.trim() : null; };
  return {
    asin: d.getAttribute('data-asin'),
    nome: ((d.querySelector('[data-cy="title-recipe"]') || d.querySelector('h2') || {}).innerText || '').replace(/\s+/g, ' ').trim(),
    preco: t('.a-price:not(.a-text-price) .a-offscreen'),
    riscado: t('.a-price.a-text-price .a-offscreen'),
  };
})
"""


def abrir(pagina, url):
    from listagens import abrir as _abrir
    return _abrir(pagina, url)


class BloqueioAmazon(Exception):
    pass


def listar_amazon(nav, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    p = nav.pagina
    vistos: set[str] = set()
    for n in range(1, max_paginas + 1):
        alvo = url if n == 1 else _com_parametro(url, page=n)
        resp = abrir(p, alvo)
        corpo = p.content()
        if (resp and resp.status in (429, 503)) or "captcha" in corpo.lower() or "validateCaptcha" in corpo:
            raise BloqueioAmazon(
                f"a Amazon bloqueou o pedido (HTTP {resp.status if resp else '?'}). "
                "Tente mais tarde ou a partir de casa; não se contorna o bloqueio."
            )
        try:
            p.wait_for_selector('div[data-component-type="s-search-result"]', timeout=15000)
        except Exception:
            if n == 1:
                raise BloqueioAmazon(
                    f"a pesquisa veio sem resultados ('{p.title()}'); provavelmente um bloqueio temporário."
                )
            return
        novos = 0
        for c in p.evaluate(_JS_AMAZON):
            if not c["asin"] or c["asin"] in vistos or not c["preco"]:
                continue
            vistos.add(c["asin"])
            novos += 1
            try:
                preco = _num(c["preco"])
            except ValueError:
                continue
            ref = None
            if c["riscado"]:
                try:
                    ref = _num(c["riscado"])
                except ValueError:
                    pass
            yield Produto(
                loja="amazon",
                genero=genero_pelo_nome(c["nome"] or ""),
                url=f"https://www.amazon.es/dp/{c['asin']}",
                nome=c["nome"] or "",
                preco=preco,
                preco_referencia=ref if ref and ref > preco else None,
                nota="Tamanhos não verificados: confirme se há o seu.",
            )
        if novos == 0:
            return
        # A Amazon é sensível a pedidos seguidos: pausa maior
        p.wait_for_timeout(int((pausa * 3 + random.uniform(1, 4)) * 1000))
