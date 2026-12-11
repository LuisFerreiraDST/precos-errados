"""
Lista de desejos com preço-alvo (desejos.toml).

Para cada desejo, todas as lojas lidas são comparadas: se um produto cujo nome
tem TODAS as palavras de `procurar` (e nenhuma de `excluir`) aparecer ao
preço-alvo ou abaixo, sai logo um aviso "🎯 Preço-alvo atingido".
"""
from __future__ import annotations

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from deteccao import Alerta
from lojas import Produto


# Acessórios: "Capa iPhone 18 Pro" não é um iPhone 18 Pro (desligue com incluir_acessorios = true)
_ACESSORIOS = re.compile(
    r"\b(capa|capas|case|pel[ií]cula|vidro temperado|protetor|cabo|carregador|adaptador|suporte|bolsa|"
    r"bracelete|correia|skin|autocolante|tapete|mousepad|grip|recondicionad\w*|usad[oa]|compat[ií]vel)\b",
    re.I,
)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


@dataclass
class Desejo:
    nome: str
    alternativas: list[list[str]]  # basta uma: cada uma é uma lista de palavras que têm de aparecer todas
    preco_maximo: float
    excluir: re.Pattern | None = None
    preco_minimo: float = 0.0  # abaixo disto ignora (ex.: capas e acessórios baratos)
    lojas: list[str] | None = None
    incluir_acessorios: bool = False

    def serve(self, p: Produto) -> bool:
        if self.lojas and p.loja not in self.lojas:
            return False
        if not (self.preco_minimo <= p.preco <= self.preco_maximo):
            return False
        n = f" {_norm(p.nome)} "
        if not any(all(f" {w} " in n or (len(w) > 3 and w in n) for w in palavras) for palavras in self.alternativas):
            return False
        if not self.incluir_acessorios and _ACESSORIOS.search(p.nome):
            return False
        return not (self.excluir and self.excluir.search(p.nome))


def carregar(caminho: Path) -> list[Desejo]:
    if not caminho.exists():
        return []
    desejos = []
    for d in tomllib.loads(caminho.read_text(encoding="utf-8")).get("desejo", []):
        try:
            desejos.append(
                Desejo(
                    nome=d.get("nome") or str(d["procurar"]),
                    alternativas=[_norm(x).split() for x in ([d["procurar"]] if isinstance(d["procurar"], str) else d["procurar"])],
                    preco_maximo=float(d["preco_maximo"]),
                    excluir=re.compile(d["excluir"], re.I) if d.get("excluir") else None,
                    preco_minimo=float(d.get("preco_minimo", 0)),
                    lojas=d.get("lojas"),
                    incluir_acessorios=bool(d.get("incluir_acessorios", False)),
                )
            )
        except (KeyError, ValueError, re.error) as e:
            print(f"[aviso] desejo inválido em {caminho.name}: {d} ({e})")
    return desejos


def verificar_desejos(p: Produto, desejos: list[Desejo]) -> list[Alerta]:
    for d in desejos:
        if d.serve(p):
            return [Alerta(p, f"preço-alvo atingido: {d.nome} (alvo ≤ {d.preco_maximo:.2f} €)", d.preco_maximo, nivel="alvo")]
    return []
