"""Erros de imputação: preços que parecem mal escritos por quem os introduziu na loja.

São os erros de preço mais valiosos, porque não são descontos: alguém se enganou ao escrever.
Compara o preço com cada referência que houver (preço riscado, histórico do produto, outras lojas
com o mesmo produto, preço oficial) e procura os padrões típicos:

  - vírgula no sítio errado ......... 129,90 € em vez de 1299 € (÷10 ou ÷100)
  - algarismo a menos ............... 199 € em vez de 1199 € / 1999 €
  - algarismo trocado ............... 243 € em vez de 843 € (só o primeiro algarismo muda)
  - preço de marcação ............... 0,01 €, 1 €, 0,99 € num produto de centenas de euros
  - preço de outra versão ........... o modelo de 2 TB ao preço do de 512 GB
  - preço sem IVA ................... exatamente o preço ÷ 1,23 (desconto pequeno, mas é engano)
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median


@dataclass
class Engano:
    tipo: str           # virgula | algarismo | trocado | marcacao | variante | iva
    descricao: str
    normal: float       # o preço que devia ser
    forte: bool         # True: quase de certeza um engano (merece alarme de "erro")


_MARCACAO = {0.01, 0.1, 0.5, 0.99, 1.0, 1.99, 2.0, 5.0, 9.99}


def _perto(a: float, b: float, tol: float) -> bool:
    return b > 0 and abs(a - b) <= b * tol


def _euros(x: float) -> str:
    return f"{x:.2f}".replace(".", ",") + " €"


def _sem_um_algarismo(curto: str, longo: str) -> bool:
    return len(longo) == len(curto) + 1 and any(longo[:i] + longo[i + 1:] == curto for i in range(len(longo)))


def procurar(preco: float, referencias: list[tuple[str, float]], variantes: list[float] | None = None) -> Engano | None:
    """referencias: [(de onde vem, valor)], ex.: [("preço riscado", 1299.0), ("outras lojas", 1249.0)]."""
    refs = [(f, v) for f, v in referencias if v and v >= 20 and v > preco]
    if preco <= 0 or not refs:
        return None
    candidatos: list[Engano] = []
    for fonte, r in refs:
        riscado = "riscado" in fonte  # o riscado é muitas vezes inflacionado: exige uma diferença maior
        if preco in _MARCACAO and preco <= r * 0.05 and r >= 40:
            candidatos.append(Engano("marcacao", f"preço de marcação ({_euros(preco)}) num produto de {_euros(r)} ({fonte})", r, True))
        for fator, nome in ((10, "÷10"), (100, "÷100")):
            if _perto(preco * fator, r, 0.06):
                candidatos.append(Engano("virgula", f"parece a vírgula no sítio errado: {_euros(preco)} em vez de ~{_euros(r)} ({fonte}, {nome})", r, True))
        pi, ri = str(int(round(preco))), str(int(round(r)))
        if preco <= r * 0.6 and len(ri) >= 3:
            if _sem_um_algarismo(pi, ri) and preco <= r * (0.2 if riscado else 0.35):
                candidatos.append(Engano("algarismo", f"parece faltar um algarismo: {pi} € em vez de {ri} € ({fonte})", r, True))
            # 199,99 e 499,99 acabam igual por serem preços redondos, não por engano: não conta
            elif not riscado and len(pi) == len(ri) and pi[1:] == ri[1:] and pi[0] != ri[0] and int(ri[1:]) % 50 not in (0, 49):
                candidatos.append(Engano("trocado", f"só o primeiro algarismo muda: {pi} € em vez de {ri} € ({fonte})", r, True))
        # Sem IVA: só contra o histórico do próprio produto (outras lojas podem ter outra versão; descontos de ~19% sobre o riscado coincidem muitas vezes)
        if "habitual" in fonte and _perto(preco, r / 1.23, 0.002):
            candidatos.append(Engano("iva", f"é o preço sem IVA: {_euros(preco)} = {_euros(r)} ÷ 1,23 ({fonte})", r, False))
    if variantes:
        normal = median(v for _, v in refs)
        for v in variantes:
            if v < normal * 0.7 and _perto(preco, v, 0.02) and preco <= normal * 0.6:
                candidatos.append(Engano("variante", f"parece o preço de outra versão mais barata ({_euros(v)}) em vez de ~{_euros(normal)}", normal, True))
                break
    if not candidatos:
        return None
    # mais forte primeiro; entre iguais, o que se apoia na referência mais alta
    candidatos.sort(key=lambda e: (not e.forte, -e.normal))
    return candidatos[0]


def referencias(p, historico: list[float], outros_ean, oficial, mesmo_modelo) -> list[tuple[str, float]]:
    refs: list[tuple[str, float]] = []
    if p.preco_referencia:
        refs.append(("preço riscado da loja", p.preco_referencia))
    if historico:
        refs.append(("o preço habitual deste produto", median(historico[-10:])))
    outros = [v for _, v in (outros_ean or [])] + [v for _, v in (mesmo_modelo or [])]
    if outros:
        refs.append(("outras lojas", median(outros)))
    if oficial:
        refs.append((f"preço oficial {oficial[0]}", oficial[1]))
    return refs


def aplicar(alertas: list, p, historico, outros_ean, irmaos, oficial, mesmo_modelo, nota, razoes, justo, cfg) -> list:
    """Junta o engano (se houver) aos alertas: sobe a nota, põe a explicação em primeiro lugar e,
    se o engano for claro, passa a "erro" (ou cria o alerta se nenhuma regra tinha disparado)."""
    from deteccao import Alerta
    refs = referencias(p, historico, outros_ean, oficial, mesmo_modelo)
    if irmaos and len(irmaos) >= 2:
        refs.append(("outras versões do mesmo produto", median(irmaos)))
    e = procurar(p.preco, refs)
    if not e:
        return alertas
    texto = "✍️ " + e.descricao
    nota = min(100, (nota or 0) + (20 if e.forte else 5))
    razoes = [texto] + [r for r in (razoes or []) if r != texto]
    if not alertas and (e.forte or p.preco <= e.normal * 0.75):
        alertas = [Alerta(p, texto, e.normal, "erro" if e.forte else "promocao")]
    if e.forte:
        alertas = alertas[:1]  # um engano de escrita é um aviso só, mesmo que várias regras tenham disparado
    for a in alertas:
        a.pontuacao, a.razoes = nota, razoes
        a.preco_justo = justo or e.normal
        if e.forte:
            a.nivel = "erro"
            a.motivo = texto
            a.preco_normal = max(a.preco_normal or 0, e.normal)
    return alertas
