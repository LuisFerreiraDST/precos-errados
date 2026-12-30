"""
Lojas oficiais das marcas.

- Logitech G (loja espanhola, em euros; logitechg.com redireciona para logitech.com):
  cartões com o preço atual, o preço riscado e um selo "X € de descuento" que NÃO é preço.
  Inclui a secção de recondicionados certificados, onde aparecem muitas vezes preços baixos.
- Samsung Portugal: lida pelos dados estruturados (JSON-LD), através de tentativa.py.

Corsair e HyperX ficaram de fora: a Corsair bloqueia (HTTP 403) e a HyperX só vende em dólares.
"""
from __future__ import annotations

import random
from typing import Iterator
from urllib.parse import urljoin

from lojas import Produto, _num

_JS_LOGITECH = r"""
() => {
  const out = [], vistos = new Set();
  for (const a of document.querySelectorAll('a[href*="/shop/p/"]')) {
    const href = a.getAttribute('href');
    if (vistos.has(href)) continue;
    // sobe até ao cartão que tem o preço deste produto (e não o dos vizinhos)
    let e = a;
    while (e.parentElement && !/€/.test(e.innerText) &&
           new Set([...e.parentElement.querySelectorAll('a[href*="/shop/p/"]')].map(x => x.getAttribute('href'))).size <= 1) e = e.parentElement;
    if (!/€/.test(e.innerText)) continue;
    vistos.add(href);
    const folhas = [...e.querySelectorAll('*')].filter(x => x.children.length === 0 && /€/.test(x.textContent));
    const riscado = folhas.find(x => /line-through/.test(x.className));
    const atual = folhas.find(x => x !== riscado && !/descuento|ahorra|desconto/i.test(x.textContent));
    const t = e.querySelector('.product-title, h2, h3');
    const sub = e.querySelector('p');
    out.push({url: href, nome: ((t ? t.textContent : a.textContent) + ' ' + (sub ? sub.textContent : '')).replace(/\s+/g, ' ').trim(),
              preco: atual ? atual.textContent : null, riscado: riscado ? riscado.textContent : null,
              esgotado: /agotado|sin existencias|no disponible/i.test(e.innerText)});
  }
  return out;
}
"""


def listar_logitech(nav, url: str, max_paginas: int, pausa: float) -> Iterator[Produto]:
    from listagens import abrir

    p = nav.pagina
    resp = abrir(p, url)
    if resp and resp.status >= 400:
        print(f"  [logitech] {url} -> HTTP {resp.status}")
        return
    try:
        p.wait_for_selector('a[href*="/shop/p/"]', timeout=20000)
    except Exception:
        return
    p.wait_for_timeout(2500)
    for _ in range(max(0, max_paginas - 1)):  # mais produtos aparecem com scroll
        p.mouse.wheel(0, 5000)
        p.wait_for_timeout(int((pausa / 2 + random.uniform(0.5, 1.5)) * 1000))
    for c in p.evaluate(_JS_LOGITECH):
        if not c["preco"] or not c["nome"]:
            continue
        try:
            preco = _num(c["preco"])
            ref = _num(c["riscado"]) if c["riscado"] else None
        except ValueError:
            continue
        yield Produto(loja="logitech", url=urljoin(p.url, c["url"]), nome=c["nome"][:200], preco=preco,
                      preco_referencia=ref if ref and ref > preco else None, disponivel=not c["esgotado"])
