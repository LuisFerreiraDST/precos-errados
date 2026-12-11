"""Leitura de preços a partir das páginas públicas de produto de cada loja."""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse


@dataclass
class Produto:
    loja: str
    url: str
    nome: str
    preco: float
    preco_referencia: float | None = None  # PVPR / preço riscado, se a loja o mostrar
    ean: str | None = None
    disponivel: bool = True
    tamanho: str | None = None  # só lojas que mostram variantes (ex.: Urban Project)
    genero: str | None = None   # "homem", "mulher" ou None (unissexo / não se sabe)
    nota: str | None = None     # informação extra para o aviso


class ErroLeitura(Exception):
    pass


def _num(txt: str) -> float:
    """'1.299,99' / '1299.99' / '25' -> float"""
    t = re.sub(r"[^\d.,]", "", txt)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t)


def _json_ld(h: str):
    for bloco in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S):
        try:
            dados = json.loads(bloco)
        except json.JSONDecodeError:
            continue
        for item in dados if isinstance(dados, list) else [dados]:
            if isinstance(item, dict):
                yield item


# --------------------------------------------------------------------------- Worten
def ler_worten(url: str, h: str) -> Produto:
    for item in _json_ld(h):
        if item.get("@type") != "Product":
            continue
        oferta = item.get("offers") or {}
        if isinstance(oferta, list):
            oferta = oferta[0] if oferta else {}
        preco = oferta.get("price") or oferta.get("lowPrice")
        if preco is None:
            break
        return Produto(
            loja="worten",
            url=url,
            nome=html.unescape(item.get("name", "")).strip(),
            preco=float(preco),
            ean=item.get("gtin13") or item.get("gtin"),
            disponivel="InStock" in str(oferta.get("availability", "InStock")),
        )
    raise ErroLeitura("Worten: não encontrei JSON-LD de produto com preço")


# --------------------------------------------------------------------- Radio Popular
def ler_radiopopular(url: str, h: str) -> Produto:
    m = re.search(r'itemprop="price"\s+content="([0-9.,]+)"', h)
    if not m:
        raise ErroLeitura("Radio Popular: não encontrei itemprop=price")
    preco = _num(m.group(1))

    nome = ""
    t = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', h) or re.search(r"<title>([^<]+)", h)
    if t:
        nome = html.unescape(t.group(1)).split("|")[0].strip()

    ref = None
    # PVPR* €25<sup ...>,99</sup>
    p = re.search(r'PVPR\*?\s*€\s*([0-9.]+)\s*(?:<sup[^>]*>\s*(,\d+)\s*</sup>)?', h)
    if p:
        ref = _num(p.group(1) + (p.group(2) or ""))

    return Produto(
        loja="radiopopular",
        url=url,
        nome=nome,
        preco=preco,
        preco_referencia=ref,
    )


# ----------------------------------------------------------------------------- Fnac
def ler_fnac(url: str, h: str) -> Produto:
    # A Fnac serve uma página anti-bot a pedidos automáticos. Se um dia a página
    # vier normal, o JSON-LD de produto é o caminho mais estável.
    for item in _json_ld(h):
        if item.get("@type") == "Product":
            oferta = item.get("offers") or {}
            if isinstance(oferta, list):
                oferta = oferta[0] if oferta else {}
            if oferta.get("price") is not None:
                return Produto(
                    loja="fnac",
                    url=url,
                    nome=html.unescape(item.get("name", "")).strip(),
                    preco=float(oferta["price"]),
                    ean=item.get("gtin13") or item.get("gtin"),
                )
    raise ErroLeitura("Fnac: página sem dados de produto (provavelmente bloqueio anti-bot)")


LEITORES = {
    "www.worten.pt": ler_worten,
    "worten.pt": ler_worten,
    "www.radiopopular.pt": ler_radiopopular,
    "radiopopular.pt": ler_radiopopular,
    "www.fnac.pt": ler_fnac,
    "fnac.pt": ler_fnac,
}


def ler_produto(url: str, h: str) -> Produto:
    host = urlparse(url).netloc.lower()
    leitor = LEITORES.get(host)
    if not leitor:
        raise ErroLeitura(f"Loja não suportada: {host}")
    p = leitor(url, h)
    p.url = urljoin(url, p.url)
    return p
