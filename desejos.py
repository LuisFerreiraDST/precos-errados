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
    r"bracelete|correia|skin|autocolante|tapete|mousepad|grip|recondic\w*|reacondicionad\w*|renovad[oa]|reformad[oa]s?|[abc]\s*grade|(?:gr?a?r?de|garde)\s*[abc]\+?|como novo|semi-?novo|refurbished|usad[oa]|compat[ií]vel)\b",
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
    desconto: float | None = None    # alvo automático = mediana de 30 dias x (1 - desconto)
    fixo: bool = False               # true = usar sempre preco_maximo, nunca o automático
    abaixo_minimo: float | None = None  # quanto abaixo do mais barato do mês (None = valor do config)
    padrao: re.Pattern | None = None  # alternativa a "procurar": expressão regular sobre o nome
    alvo_auto: float | None = None   # calculado em cada leitura a partir do histórico
    mediana: float | None = None
    minimo_30d: float | None = None

    @property
    def alvo(self) -> float:
        return self.alvo_auto if (self.alvo_auto and not self.fixo) else self.preco_maximo

    def reconhece(self, loja: str, nome: str) -> bool:
        """O produto corresponde a este desejo (ignora o preço)?"""
        if self.lojas and loja not in self.lojas:
            return False
        if self.padrao is not None:
            if not self.padrao.search(nome):
                return False
        else:
            n = f" {_norm(nome)} "
            if not any(all(f" {w} " in n or (len(w) > 3 and w in n) for w in palavras) for palavras in self.alternativas):
                return False
        if not self.incluir_acessorios and _ACESSORIOS.search(nome):
            return False
        return not (self.excluir and self.excluir.search(nome))

    def serve(self, p: Produto) -> bool:
        return self.preco_minimo <= p.preco <= self.alvo and self.reconhece(p.loja, p.nome)


def carregar(caminho: Path) -> list[Desejo]:
    if not caminho.exists():
        return []
    desejos = []
    for d in tomllib.loads(caminho.read_text(encoding="utf-8")).get("desejo", []):
        try:
            desejos.append(
                Desejo(
                    nome=d.get("nome") or str(d.get("procurar") or d["padrao"]),
                    alternativas=[_norm(x).split() for x in ([d["procurar"]] if isinstance(d.get("procurar", []), str) else d.get("procurar", []))],
                    preco_maximo=float(d["preco_maximo"]),
                    excluir=re.compile(d["excluir"], re.I) if d.get("excluir") else None,
                    preco_minimo=float(d.get("preco_minimo", 0)),
                    lojas=d.get("lojas"),
                    incluir_acessorios=bool(d.get("incluir_acessorios", False)),
                    desconto=float(d["desconto"]) if "desconto" in d else None,
                    fixo=bool(d.get("fixo", False)),
                    abaixo_minimo=float(d["abaixo_minimo"]) if "abaixo_minimo" in d else None,
                    padrao=re.compile(d["padrao"], re.I) if d.get("padrao") else None,
                )
            )
        except (KeyError, ValueError, re.error) as e:
            print(f"[aviso] desejo inválido em {caminho.name}: {d} ({e})")
    return desejos


def calcular_alvos(db, desejos: list[Desejo], cfg: dict) -> None:
    """Alvo automático de cada desejo, a partir dos preços dos últimos 30 dias de todos os
    produtos que lhe correspondem (todas as lojas): o menor entre a mediana menos o desconto
    e o preço mais baixo do mês menos 5%. Precisa de leituras
    em pelo menos `desejos_dias_minimos` dias diferentes; até lá vale o preco_maximo fixo."""
    from datetime import datetime, timedelta, timezone
    from statistics import median

    if not cfg.get("desejos_automaticos", True) or not desejos:
        return
    desde = (datetime.now(timezone.utc) - timedelta(days=cfg.get("desejos_dias_historico", 30))).isoformat()
    produtos = db.execute(
        "SELECT p.url, p.loja, p.nome FROM produtos p WHERE p.ativo=1 AND EXISTS (SELECT 1 FROM precos pc WHERE pc.url=p.url AND pc.quando>=?)",
        (desde,),
    ).fetchall()
    for d in desejos:
        urls = [u for u, l, n in produtos if n and d.reconhece(l, n)]
        if not urls:
            continue
        precos, dias = [], set()
        for i in range(0, len(urls), 500):
            lote = urls[i : i + 500]
            marcas = ",".join("?" * len(lote))
            for url, preco, quando in db.execute(
                f"SELECT url, preco, quando FROM precos WHERE quando>=? AND url IN ({marcas})", (desde, *lote)
            ):
                if preco < d.preco_minimo:  # acessórios baratos não contam para o preço habitual
                    continue
                precos.append(preco)
                dias.add(quando[:10])
        if len(dias) < cfg.get("desejos_dias_minimos", 1) or len(precos) < 3:
            continue
        desconto = d.desconto if d.desconto is not None else cfg.get("desejos_desconto", 0.20)
        d.mediana = median(precos)
        # Duas condições: bem abaixo da mediana E abaixo do mais barato visto no mês.
        # Sem a 2.ª, a versão barata de um grupo misto (iPad 128 GB vs 1 TB) disparava sempre.
        d.minimo_30d = min(precos)
        abaixo = d.abaixo_minimo if d.abaixo_minimo is not None else cfg.get("desejos_abaixo_minimo", 0.05)
        d.alvo_auto = round(min(d.mediana * (1 - desconto), d.minimo_30d * (1 - abaixo)), 2)


def verificar_desejos(p: Produto, desejos: list[Desejo]) -> list[Alerta]:
    for d in desejos:
        if d.serve(p):
            if d.alvo_auto and not d.fixo:
                motivo = (f"preço-alvo atingido: {d.nome} (alvo automático ≤ {d.alvo:.2f} €; "
                          f"últimos 30 dias: mediana {d.mediana:.2f} €, mais barato {d.minimo_30d:.2f} €)")
            else:
                motivo = f"preço-alvo atingido: {d.nome} (alvo ≤ {d.alvo:.2f} €)"
            return [Alerta(p, motivo, d.alvo, nivel="alvo")]
    return []
