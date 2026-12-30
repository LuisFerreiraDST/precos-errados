"""
Lojas que bloqueiam servidores (Cloudflare / Akamai): tentativa a partir de casa.

PCDiga, PCComponentes, Chip7 e Novo Atalho mostram um desafio anti-bot à cloud e ao
GitHub. A partir do computador de casa, com um browser normal, às vezes deixam ler.
Aqui faz-se uma tentativa honesta:

- abre a página uma vez, com o mesmo browser das outras lojas (sem disfarces, sem
  resolver captchas, sem proxies);
- se aparecer o desafio anti-bot, a loja é saltada até ao fim desta leitura e fica
  escrito no registo; não se insiste nem se tenta contornar;
- se a página abrir, lê os produtos por dados estruturados (JSON-LD / microdata) e,
  se não houver, por uma leitura genérica dos cartões (nome, link e preço).

Como não é possível ver estas lojas a partir da cloud, a leitura é genérica e
experimental: os avisos destas lojas trazem uma nota a pedir para confirmar o preço.
"""
from __future__ import annotations

import random
import re
from typing import Iterator
from urllib.parse import urljoin, urlparse

from lojas import Produto, _num

_bloqueadas: set[str] = set()   # lojas que mostraram o desafio nesta leitura

# Frases: só no título; marcas técnicas: no HTML (uma página normal pode dizer "espere um momento")
_DESAFIO = re.compile(r"just a moment|attention required|access denied|^um momento|^un momento|verify you are human|"
                      r"verifique que é humano", re.I)
_DESAFIO_TEC = re.compile(r"cf-chl|challenges\.cloudflare\.com|captcha-delivery|_incapsula_|px-captcha", re.I)

_JS = r"""
() => {
  const out = [];
  const preco = (v) => (v == null ? null : String(v));
  // 1) JSON-LD
  const visitar = (o) => {
    if (!o || typeof o !== 'object') return;
    if (Array.isArray(o)) { o.forEach(visitar); return; }
    const t = [].concat(o['@type'] || []);
    if (t.includes('Product') && o.name) {
      let of = o.offers || {};
      if (Array.isArray(of)) of = of[0] || {};
      const p = of.price ?? of.lowPrice;
      if (p != null) out.push({fonte: 'jsonld', nome: o.name, url: o.url || of.url || '', preco: preco(p),
                               ref: null, esgotado: /OutOfStock|SoldOut|Discontinued/.test(of.availability || '')});
    }
    if (o.item) visitar(o.item);
    ['itemListElement', '@graph', 'mainEntity', 'hasPart'].forEach(k => o[k] && visitar(o[k]));
  };
  document.querySelectorAll('script[type="application/ld+json"]').forEach(s => {
    try { visitar(JSON.parse(s.textContent)); } catch (e) {}
  });
  if (out.length > 3) return out;
  // 2) Microdata
  document.querySelectorAll('[itemtype*="schema.org/Product"]').forEach(d => {
    const g = (sel, at) => { const e = d.querySelector(sel); return e ? (e.getAttribute(at) || e.textContent || '').trim() : null; };
    const p = g('[itemprop="price"]', 'content');
    const n = g('[itemprop="name"]', 'content');
    const a = d.querySelector('a[href]');
    if (p && n) out.push({fonte: 'microdata', nome: n, url: g('[itemprop="url"]', 'href') || (a && a.getAttribute('href')) || '',
                          preco: p, ref: null, esgotado: /OutOfStock/.test(g('[itemprop="availability"]', 'href') || '')});
  });
  if (out.length > 3) return out;
  // 3) Leitura genérica: cartões com um link de produto e um preço em euros
  const reP = /(\d{1,3}(?:[ .\u00a0]\d{3})*,\d{2}|\d+(?:[.,]\d{2})?)\s*€|€\s*(\d{1,3}(?:[ .\u00a0]\d{3})*(?:,\d{2})?)/g;
  const vistos = new Set();
  const folhas = [...document.querySelectorAll('body *')].filter(e =>
    e.children.length === 0 && /€/.test(e.textContent) && e.textContent.length < 40 && !/m[eê]s|\/m\b|poupa|desde/i.test(e.textContent));
  for (const f of folhas) {
    let c = f.parentElement, nivel = 0;
    while (c && nivel < 8) {
      const links = [...c.querySelectorAll('a[href]')].filter(a => a.textContent.trim().length > 15 || a.querySelector('img[alt]'));
      if (links.length) break;
      c = c.parentElement; nivel++;
    }
    if (!c || nivel >= 8) continue;
    const a = [...c.querySelectorAll('a[href]')].sort((x, y) => y.textContent.trim().length - x.textContent.trim().length)[0];
    const href = a.getAttribute('href');
    if (!href || vistos.has(href) || href.startsWith('#') || href.startsWith('javascript')) continue;
    // o cartão não pode ser a página inteira: no máximo uns poucos links de produto
    if (c.querySelectorAll('a[href]').length > 12) continue;
    vistos.add(href);
    // "40 € de desconto", "poupa 20 €", "-15 €" não são preços
    const txt = (c.innerText || '').replace(/(?:poupa|poupe|ahorra|ahorras|save|economiza)\s*[\d.,\s\u00a0]+€/gi, ' ')
      .replace(/[-−][\d.,\s\u00a0]+€|[\d.,\s\u00a0]+€\s*(?:de\s+)?(?:desconto|descuento|dto\.?|off)/gi, ' ');
    const precos = [...txt.matchAll(reP)].map(m => m[1] || m[2]).filter(Boolean);
    if (!precos.length) continue;
    const riscado = c.querySelector('s, del, strike, [class*="old"], [class*="strike"], [class*="was"], [class*="before"], [class*="riscad"], [class*="anterior"]');
    const img = c.querySelector('img[alt]');
    const nome = (a.textContent.trim().length > 15 ? a.textContent : (img ? img.alt : a.textContent)).replace(/\s+/g, ' ').trim();
    out.push({fonte: 'generica', nome, url: href, precos, riscado: riscado ? riscado.textContent : null,
              esgotado: /esgotad|indispon|sem stock|agotado/i.test(txt)});
  }
  return out;
}
"""


def _loja(host: str) -> str:
    h = host.replace("www.", "")
    return h.split(".")[0]


def listar_tentativa(nav, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    host = urlparse(url).netloc
    loja = _loja(host)
    if loja in _bloqueadas:
        print(f"  [{loja}] saltada: já mostrou o desafio anti-bot nesta leitura")
        return
    from listagens import abrir
    p = nav.pagina
    resp = abrir(p, url)
    p.wait_for_timeout(int((3 + random.uniform(0, 2)) * 1000))
    corpo = p.content()
    estado = resp.status if resp else 0
    if estado in (403, 429, 503) or _DESAFIO.search((p.title() or "").strip()) or _DESAFIO_TEC.search(corpo[:30000]):
        _bloqueadas.add(loja)
        print(f"  [{loja}] bloqueada pelo anti-bot (HTTP {estado}, '{(p.title() or '')[:40]}'): saltada, não se contorna")
        return
    # Algumas listagens carregam mais produtos com scroll, como faria uma pessoa
    for _ in range(max(0, max_paginas - 1)):
        p.mouse.wheel(0, 6000)
        p.wait_for_timeout(int((pausa / 2 + random.uniform(0.5, 1.5)) * 1000))

    cartoes = p.evaluate(_JS)
    fontes = {c["fonte"] for c in cartoes}
    vistos: set[str] = set()
    n = 0
    for c in cartoes:
        u = urljoin(url, c.get("url") or "").split("#")[0]
        if not c.get("nome") or not u or u in vistos or urlparse(u).netloc.replace("www.", "") != host.replace("www.", ""):
            continue
        try:
            if c["fonte"] == "generica":
                valores = sorted({_num(x) for x in c["precos"] if _num(x) > 0})
                if not valores:
                    continue
                preco = valores[0]
                ref = None
                if c.get("riscado") and len(valores) > 1:
                    ref = valores[-1]
            else:
                preco, ref = _num(c["preco"]), None
        except ValueError:
            continue
        if preco <= 0:
            continue
        vistos.add(u)
        n += 1
        yield Produto(
            loja=loja,
            url=u,
            nome=c["nome"][:200],
            preco=preco,
            preco_referencia=ref if ref and ref > preco else None,
            disponivel=not c.get("esgotado"),
            nota="Leitura experimental desta loja: confirme o preço na página antes de comprar.",
        )
    print(f"  [{loja}] página aberta: {n} produtos ({', '.join(sorted(fontes)) or 'nenhum formato reconhecido'})")
