"""
Leitura de preços diretamente das páginas de categoria (listagens), num browser.

Worten e Radio Popular carregam as listagens por JavaScript, por isso usamos o
Playwright para abrir a página como um visitante normal e ler os cartões de
produto. Uma página de listagem dá dezenas de preços de uma vez.
"""
from __future__ import annotations

import os
import random
import re
from typing import Iterator
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from lojas import Produto, _num

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"

_JS_WORTEN = r"""
() => [...document.querySelectorAll('span[itemtype*="Offer"][itemid^="/produtos/"]')].map(o => {
  const card = o.closest('[class*="product-card"]:not([class*="product-card__"])') || o.parentElement.parentElement;
  const meta = o.querySelector('meta[itemprop="price"]');
  const riscado = o.querySelector('.price__scratched-price');
  const link = card.querySelector('a.product-card__link') || card.querySelector('a[href^="/produtos/"]');
  const vendedor = card.querySelector('.product-card__seller b');
  return {
    url: o.getAttribute('itemid'),
    preco: meta ? meta.getAttribute('content') : null,
    riscado: riscado ? riscado.textContent : null,
    nome: link ? link.innerText.trim() : '',
    sku: link ? link.getAttribute('data-sku') : null,
    vendedor: vendedor ? vendedor.innerText.trim() : null,
  };
})
"""

_JS_RP = r"""
() => [...document.querySelectorAll('article[itemtype*="schema.org/Product"]')].map(a => {
  const m = (sel) => { const e = a.querySelector(sel); return e ? (e.getAttribute('content') || e.innerText) : null; };
  const link = a.querySelector('a[href*="/produto/"]');
  const mp = a.textContent.match(/PVPR\*?\s*€?\s*(\d[\d.]*)(?:\s*,\s*(\d{2}))?/);
  const pvpr = mp ? mp[1] + (mp[2] ? ',' + mp[2] : '') : null;
  return {
    url: link ? link.href : null,
    nome: m('meta[itemprop="name"]'),
    ean: m('meta[itemprop="gtin13"]'),
    preco: m('[itemprop="price"]'),
    pvpr: pvpr || null,
    disponivel: (m('meta[itemprop="availability"]') || 'InStock').includes('InStock'),
  };
})
"""


def _com_parametro(url: str, **params) -> str:
    partes = urlparse(url)
    q = dict(parse_qsl(partes.query, keep_blank_values=True))
    q.update({k: str(v) for k, v in params.items()})
    return urlunparse(partes._replace(query=urlencode(q)))


def abrir(pagina, url: str, tentativas: int = 2):
    """pagina.goto com uma nova tentativa para falhas passageiras (ligação cortada, timeout)."""
    for i in range(tentativas):
        try:
            return pagina.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            if i == tentativas - 1:
                # mensagem curta: só a 1.ª linha do erro do Playwright
                raise RuntimeError(str(e).splitlines()[0].replace("Page.goto: ", "")) from None
            pagina.wait_for_timeout(20000)


class Navegador:
    """Um browser Chromium partilhado por toda a varredura."""

    def __init__(self, executavel: str | None = None):
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        exe = executavel or os.environ.get("CHROMIUM_PATH") or None
        self._browser = None
        if not exe and os.name == "nt":
            # No Windows usa o Edge que já vem instalado (não é preciso descarregar o Chromium)
            for canal in ("msedge", "chrome"):
                try:
                    self._browser = self._pw.chromium.launch(channel=canal)
                    break
                except Exception:
                    continue
        if self._browser is None:
            self._browser = self._pw.chromium.launch(executable_path=exe)
        self._ctx = self._browser.new_context(user_agent=USER_AGENT, locale="pt-PT", viewport={"width": 1366, "height": 900})
        # Imagens e tipos de letra não são precisos: poupa banda à loja e a nós
        self._ctx.route(
            re.compile(r".*\.(png|jpe?g|webp|gif|svg|woff2?|mp4)(\?.*)?$", re.I), lambda r: r.abort()
        )
        self.pagina = self._ctx.new_page()

    def fechar(self):
        self._ctx.close()
        self._browser.close()
        self._pw.stop()


# ---------------------------------------------------------------------------- Worten
def listar_worten(nav: Navegador, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    vistos: set[str] = set()
    for n in range(1, max_paginas + 1):
        alvo = url if n == 1 else _com_parametro(url, page=n)
        resp = abrir(nav.pagina, alvo)
        if resp and resp.status >= 400:
            print(f"  [worten] {alvo} -> HTTP {resp.status}")
            return
        try:
            nav.pagina.wait_for_selector('span[itemtype*="Offer"][itemid^="/produtos/"]', timeout=20000)
        except Exception:
            return  # página sem produtos: acabou
        nav.pagina.wait_for_timeout(1500)
        novos = 0
        for c in nav.pagina.evaluate(_JS_WORTEN):
            if not c["preco"] or c["url"] in vistos:
                continue
            vistos.add(c["url"])
            novos += 1
            ref = None
            if c["riscado"]:
                try:
                    ref = _num(c["riscado"])
                except ValueError:
                    pass
            yield Produto(
                loja="worten",
                url=urljoin("https://www.worten.pt", c["url"]),
                nome=c["nome"],
                preco=float(c["preco"]),
                preco_referencia=ref,
            )
        if novos == 0:
            return
        nav.pagina.wait_for_timeout(int((pausa + random.uniform(0, 1.5)) * 1000))


# --------------------------------------------------------------------- Radio Popular
def listar_radiopopular(nav: Navegador, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    p = nav.pagina
    resp = abrir(p, url)
    if resp and resp.status >= 400:
        print(f"  [radiopopular] {url} -> HTTP {resp.status}")
        return
    try:
        p.wait_for_selector('article[itemtype*="schema.org/Product"]', timeout=20000)
    except Exception:
        return
    # A listagem carrega mais produtos (12 de cada vez) à medida que se faz scroll
    total = p.evaluate("() => +(document.querySelector('[data-products-total]')?.dataset.productsTotal || 0)")
    anterior = -1
    for _ in range(max_paginas):
        atual = p.locator('article[itemtype*="schema.org/Product"]').count()
        if atual == anterior or (total and atual >= total):
            break
        anterior = atual
        p.mouse.wheel(0, 20000)
        p.wait_for_timeout(int((pausa / 2 + random.uniform(0.5, 1.5)) * 1000))

    vistos: set[str] = set()
    for c in p.evaluate(_JS_RP):
        if not c["url"] or not c["preco"] or c["url"] in vistos:
            continue
        vistos.add(c["url"])
        ref = None
        if c.get("pvpr"):
            try:
                ref = _num(c["pvpr"])
            except ValueError:
                pass
        yield Produto(
            loja="radiopopular",
            url=c["url"].split("?")[0],
            nome=(c["nome"] or "").strip(),
            preco=_num(c["preco"]),
            preco_referencia=ref,
            ean=c["ean"] or None,
            disponivel=c["disponivel"],
        )


# ---------------------------------------------------------------------------- Darty
# Darty Portugal (antiga MediaMarkt PT), em Shopify. A listagem vem da pesquisa da
# Algolia e só aparece no browser; cada cartão traz preço e PVPr em atributos.
_JS_DARTY = r"""
() => [...document.querySelectorAll('div.prod-wdgt[data-id]')].map(d => {
  const a = d.querySelector('a.prod-wdgt-title-lnk') || d.querySelector('a[data-product-price]');
  if (!a) return null;
  return {
    url: a.getAttribute('href'),
    nome: (d.querySelector('.prod-wdgt-title') || a).textContent.replace(/\s+/g, ' ').trim(),
    preco: a.getAttribute('data-product-price'),
    pvpr: a.getAttribute('data-product-pvpr'),
    disponivel: !!d.querySelector('[data-available="IN_STOCK"]'),
  };
}).filter(Boolean)
"""


def listar_darty(nav: Navegador, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    p = nav.pagina
    resp = abrir(p, url)
    if resp and resp.status >= 400:
        print(f"  [darty] {url} -> HTTP {resp.status}")
        return
    try:
        p.wait_for_selector("div.prod-wdgt[data-id] a[data-product-price]", timeout=25000)
    except Exception:
        return
    # 48 produtos por vez; o botão "Carregar mais produtos" traz os seguintes
    for _ in range(max_paginas - 1):
        botao = p.locator("button.pagination-item")
        if botao.count() == 0 or not botao.first.is_visible():
            break
        antes = p.locator("div.prod-wdgt[data-id]").count()
        try:
            botao.first.click(timeout=10000)
            p.wait_for_function(f"() => document.querySelectorAll('div.prod-wdgt[data-id]').length > {antes}", timeout=20000)
        except Exception:
            break
        p.wait_for_timeout(int((pausa / 2 + random.uniform(0.5, 1.5)) * 1000))

    vistos: set[str] = set()
    for c in p.evaluate(_JS_DARTY):
        if not c["url"] or not c["preco"] or c["url"] in vistos:
            continue
        vistos.add(c["url"])
        try:
            preco = float(c["preco"])
            ref = float(c["pvpr"]) if c.get("pvpr") else None
        except ValueError:
            continue
        yield Produto(
            loja="darty",
            url=urljoin("https://www.darty.pt", c["url"].split("?")[0]),
            nome=c["nome"],
            preco=preco,
            preco_referencia=ref if ref and ref > preco else None,
            disponivel=c["disponivel"],
        )


def listar(nav: Navegador, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    host = urlparse(url).netloc
    if "#descobrir:" in url:
        from tentativa import descobrir_e_listar
        yield from descobrir_e_listar(nav, url, max_paginas, pausa)
    elif "worten" in host:
        yield from listar_worten(nav, url, max_paginas, pausa)
    elif "radiopopular" in host:
        yield from listar_radiopopular(nav, url, max_paginas, pausa)
    elif "darty" in host:
        yield from listar_darty(nav, url, max_paginas, pausa)
    elif "urbanprojectstore" in host:
        from moda import listar_urbanproject
        yield from listar_urbanproject(url, max_paginas, pausa)
    elif "tommy.com" in host:
        from moda import listar_tommy
        yield from listar_tommy(nav, url, max_paginas, pausa)
    elif "globaldata" in host:
        from informatica import listar_globaldata
        yield from listar_globaldata(url, max_paginas, pausa)
    elif "ldlc.com" in host:
        from informatica import listar_ldlc
        yield from listar_ldlc(nav, url, max_paginas, pausa)
    elif "tek4life" in host:
        from informatica import listar_tek4life
        yield from listar_tek4life(url, max_paginas, pausa)
    elif "auchan" in host:
        from informatica import listar_auchan
        yield from listar_auchan(url, max_paginas, pausa)
    elif "castroelectronica" in host:
        from informatica import listar_castro
        yield from listar_castro(url, max_paginas, pausa)
    elif "amazon." in host:
        from moda import listar_amazon
        yield from listar_amazon(nav, url, max_paginas, pausa)
    elif "coolmod" in host:
        from marcas import listar_coolmod
        yield from listar_coolmod(nav, url, max_paginas, pausa)
    elif "logitech" in host:
        from marcas import listar_logitech
        yield from listar_logitech(nav, url, max_paginas, pausa)
    elif any(h in host for h in ("pcdiga", "pccomponentes", "chip7", "novoatalho", "samsung.com", "sprintersports", "alternate.es")):
        from tentativa import listar_tentativa
        yield from listar_tentativa(nav, url, max_paginas, pausa)
    else:
        # loja sem leitor próprio: tenta o leitor genérico (dados estruturados, cartões com preço)
        from tentativa import listar_tentativa
        yield from listar_tentativa(nav, url, max_paginas, pausa)
