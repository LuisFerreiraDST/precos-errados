"""
Confirmação na página do produto, antes de avisar.

A listagem às vezes engana: um preço de "a partir de", um cartão trocado, um
produto que já esgotou. Antes de enviar um aviso, abre-se a página do produto
(uma só vez, no mesmo browser da procura) e volta-se a ler:

- o preço (JSON-LD, microdata, meta tags; Amazon pelos seus próprios campos);
- se está disponível para compra;
- o "preço mais baixo dos últimos 30 dias" que a lei europeia (diretiva Omnibus)
  obriga as lojas a mostrar quando anunciam um desconto: é histórico de preços
  dado pela própria loja, de graça, e diz logo se o desconto é verdadeiro.

Se a página mostrar o desafio anti-bot, não se insiste: o aviso segue com a nota
"não foi possível confirmar".
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from lojas import _num

# Frases do desafio: só no título (o texto de uma página normal pode dizer "espere un momento")
_DESAFIO = re.compile(r"just a moment|attention required|access denied|^um momento|^un momento|verify you are human|"
                      r"verifique que é humano|robot check|captcha", re.I)
# Marcas técnicas dos anti-bot, procuradas no texto e no HTML
_DESAFIO_TEC = re.compile(r"cf-chl|challenges\.cloudflare\.com|captcha-delivery|_incapsula_|px-captcha|"
                          r"introduce los caracteres|type the characters you see", re.I)

# Texto do "preço mais baixo dos últimos 30 dias" (PT / ES / EN), seguido ou precedido do valor
_MIN30 = [
    re.compile(r"(?:pre[çc]o|precio)\s+(?:mais\s+baixo|m[aá]s\s+bajo|m[ií]nimo|inferior)[^0-9€]{0,70}?(?:30|trinta|treinta)\s+d[ií]as?"
               r"[^0-9€]{0,25}?(\d{1,3}(?:[.\s]\d{3})*(?:,\d{2})?|\d+(?:\.\d{2})?)\s*€", re.I),
    re.compile(r"(?:m[ií]nimo|mais\s+baixo|m[aá]s\s+bajo)[^0-9€]{0,20}?(?:dos|de\s+los|nos|en\s+los)?\s*[uú]ltimos\s+30\s+d[ií]as"
               r"[^0-9€]{0,25}?(\d{1,3}(?:[.\s]\d{3})*(?:,\d{2})?|\d+(?:\.\d{2})?)\s*€", re.I),
    re.compile(r"(?:lowest|previous)\s+price[^0-9€]{0,40}?30\s+days[^0-9€]{0,25}?€?\s*(\d[\d.,]*)", re.I),
]

_JS = r"""
() => {
  const precos = []; let disp = null; let nome = null;
  const visitar = (o) => {
    if (!o || typeof o !== 'object') return;
    if (Array.isArray(o)) { o.forEach(visitar); return; }
    const t = [].concat(o['@type'] || []);
    if (t.includes('Product') || t.includes('ProductGroup')) {
      nome = nome || o.name || null;
      [].concat(o.offers || []).forEach(of => {
        if (!of) return;
        [].concat(of.offers || of).forEach(x => {
          const p = x.price ?? x.lowPrice;
          if (p != null && p !== '') precos.push(String(p));
          if (x.availability) disp = (disp === true) || /InStock|LimitedAvailability|PreOrder|OnlineOnly/.test(x.availability);
        });
      });
      if (o.hasVariant) visitar(o.hasVariant);
    }
    ['@graph', 'mainEntity', 'itemListElement'].forEach(k => o[k] && visitar(o[k]));
  };
  document.querySelectorAll('script[type="application/ld+json"]').forEach(s => { try { visitar(JSON.parse(s.textContent)); } catch (e) {} });
  if (!precos.length) {
    document.querySelectorAll('[itemprop="price"]').forEach(e => {
      const v = e.getAttribute('content') || e.textContent; if (v && /\d/.test(v)) precos.push(v.trim());
    });
    const a = document.querySelector('[itemprop="availability"]');
    if (a) disp = /InStock|LimitedAvailability|PreOrder/.test(a.getAttribute('href') || a.getAttribute('content') || '');
  }
  if (!precos.length) {
    const m = document.querySelector('meta[property="product:price:amount"], meta[property="og:price:amount"]');
    if (m) precos.push(m.getAttribute('content'));
  }
  // Amazon
  let amazon = null;
  const az = document.querySelector('#corePrice_feature_div .a-price .a-offscreen, #corePriceDisplay_desktop_feature_div .a-price .a-offscreen, #apex_desktop .a-price .a-offscreen');
  if (az) {
    const av = document.querySelector('#availability');
    amazon = { preco: az.textContent, disponivel: !!document.querySelector('#add-to-cart-button, #buy-now-button') &&
               !/no disponible|não disponível|currently unavailable/i.test(av ? av.innerText : '') };
  }
  const texto = (document.body ? document.body.innerText : '').slice(0, 200000);
  return { precos, disp, nome, amazon, texto, titulo: document.title };
}
"""


@dataclass
class Confirmacao:
    estado: str                       # "confirmado", "diferente", "esgotado", "desconhecido"
    preco: float | None = None        # preço lido na página
    minimo_30d: float | None = None   # "preço mais baixo dos últimos 30 dias" mostrado pela loja
    nota: str = ""
    hora: str = ""

    @property
    def descartar(self) -> bool:
        return self.estado == "diferente"


def _valor(txt) -> float | None:
    try:
        v = _num(str(txt))
        return v if v > 0 else None
    except (ValueError, TypeError):
        return None


def minimo_30_dias(texto: str) -> float | None:
    for r in _MIN30:
        m = r.search(texto)
        if m:
            v = _valor(m.group(1).replace(" ", ""))
            if v:
                return v
    return None


class Confirmador:
    """Abre páginas de produto num separador próprio do browser da procura."""

    def __init__(self, nav, max_por_procura: int = 40):
        self.nav = nav
        self.pagina = None
        self.restantes = max_por_procura
        self.bloqueadas: set[str] = set()

    def confirmar(self, url: str, preco_listagem: float, loja: str) -> Confirmacao:
        hora = datetime.now().strftime("%H:%M")
        if loja in self.bloqueadas or self.restantes <= 0:
            return Confirmacao("desconhecido", nota="não foi possível confirmar na página", hora=hora)
        self.restantes -= 1
        try:
            if self.pagina is None:
                self.pagina = self.nav._ctx.new_page()
            resp = self.pagina.goto(url.split("#")[0], wait_until="domcontentloaded", timeout=45000)
            self.pagina.wait_for_timeout(2500)
            d = self.pagina.evaluate(_JS)
        except Exception as e:
            return Confirmacao("desconhecido", nota=f"não foi possível abrir a página ({str(e).splitlines()[0][:60]})", hora=hora)
        if (resp and resp.status in (403, 429, 503)) or _DESAFIO.search(d.get("titulo", "").strip()) or _DESAFIO_TEC.search(d["texto"][:3000]):
            self.bloqueadas.add(loja)
            return Confirmacao("desconhecido", nota="a loja não deixou abrir a página para confirmar", hora=hora)

        minimo = minimo_30_dias(d["texto"])
        disponivel = d.get("disp")
        if d.get("amazon"):
            precos = [v for v in [_valor(d["amazon"]["preco"])] if v]
            disponivel = d["amazon"]["disponivel"]
        else:
            precos = [v for v in (_valor(x) for x in d["precos"]) if v]
        if not precos:
            return Confirmacao("desconhecido", minimo_30d=minimo, nota="a página não mostra o preço de forma legível", hora=hora)
        # Página com várias versões (tamanhos, cores): basta uma ao preço da listagem
        perto = [v for v in precos if abs(v - preco_listagem) <= max(0.5, preco_listagem * 0.03)]
        preco = perto[0] if perto else min(precos)
        if preco > preco_listagem * 1.03 + 0.5:
            return Confirmacao("diferente", preco, minimo, f"na página está {preco:.2f} € (a listagem dizia {preco_listagem:.2f} €)", hora)
        if disponivel is False:
            return Confirmacao("esgotado", preco, minimo, "a página diz que está esgotado", hora)
        return Confirmacao("confirmado", preco, minimo, f"confirmado na página às {hora}", hora)

    def fechar(self):
        try:
            if self.pagina:
                self.pagina.close()
        except Exception:
            pass


def ajustar_pela_loja(alerta, c: Confirmacao) -> None:
    """Usa o 'mínimo dos últimos 30 dias' declarado pela loja para afinar a nota do aviso."""
    alerta.confirmado = c.estado
    alerta.nota_confirmacao = c.nota
    alerta.minimo_30d = c.minimo_30d
    if not c.minimo_30d or alerta.pontuacao is None:
        return
    preco = alerta.produto.preco
    razoes = alerta.razoes = list(alerta.razoes or [])
    d = 1 - preco / c.minimo_30d
    if d >= 0.20:
        alerta.pontuacao = min(100, alerta.pontuacao + 10)
        razoes.insert(0, f"{d:.0%} abaixo do mínimo dos últimos 30 dias declarado pela loja ({c.minimo_30d:.2f} €)")
    elif d >= 0.03:
        alerta.pontuacao = min(100, alerta.pontuacao + 4)
        razoes.insert(0, f"abaixo do mínimo de 30 dias declarado pela loja ({c.minimo_30d:.2f} €)")
    else:
        alerta.pontuacao = round(alerta.pontuacao * 0.7)
        razoes.insert(0, f"a loja já teve este preço nos últimos 30 dias (mínimo {c.minimo_30d:.2f} €)")
        if alerta.nivel == "erro":
            alerta.nivel = "promocao"
