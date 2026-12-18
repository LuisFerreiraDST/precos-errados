"""Regras que decidem se um preço parece um erro a favor do comprador."""
from __future__ import annotations

from dataclasses import dataclass
import re
from statistics import median

from lojas import Produto


@dataclass
class Alerta:
    produto: Produto
    motivo: str
    preco_normal: float | None  # preço com que se compara
    nivel: str = "erro"         # "erro" (limites altos) ou "promocao" (limites mais baixos)

    @property
    def desconto(self) -> float | None:
        if not self.preco_normal:
            return None
        return 1 - self.produto.preco / self.preco_normal


_JOGO = re.compile(r"^\s*jogo\b|\bjogo (ps[45]|switch|xbox|pc)\b", re.I)

# Limites do nível "promoção forte" (o nível "erro" usa os valores normais do config)
_CHAVES_PROMO = {
    "queda_historico": "promo_queda_historico",
    "desconto_referencia": "promo_desconto_referencia",
    "desconto_referencia_jogos": "promo_desconto_referencia",
    "diferenca_entre_lojas": "promo_diferenca_entre_lojas",
    "diferenca_irmaos": "promo_diferenca_irmaos",
    "diferenca_oficial": "promo_diferenca_oficial",
    "diferenca_modelo": "promo_diferenca_modelo",
}


def preco_estavel(preco: float, historico: list[float], cfg: dict) -> bool:
    """True se a mediana das últimas leituras do produto já está neste preço ou abaixo."""
    n = cfg.get("min_leituras_estavel", 3)
    if len(historico) < n:
        return False
    recentes = historico[-cfg.get("janela_historico", 10):]
    return median(recentes) <= preco * (1 + cfg.get("margem_estavel", 0.02))


def avaliar(
    p: Produto,
    historico: list[float],
    outros_precos_ean: list[tuple[str, float]],
    cfg: dict,
    irmaos: list[float] | None = None,
    oficial: tuple[str, float] | None = None,
    mesmo_modelo: list[tuple[str, float]] | None = None,
) -> list[Alerta]:
    """Primeiro procura um possível erro; se não houver e os avisos de promoção estiverem
    ligados, repete as mesmas regras com limites mais baixos e marca-os como "promocao".

    Preço estável: se o próprio produto já esteve a este preço (ou abaixo) nas últimas
    leituras, não há aviso nenhum. Um "preço riscado" de 206 € num rato que está a 59 € há
    uma semana é um desconto permanente, não um erro; só uma descida nova conta."""
    if preco_estavel(p.preco, historico, cfg):
        return []
    alertas = _regras(p, historico, outros_precos_ean, cfg, irmaos, oficial, mesmo_modelo)
    if alertas or not cfg.get("avisar_promocoes"):
        return alertas
    cfg_promo = {**cfg, **{k: cfg[v] for k, v in _CHAVES_PROMO.items() if v in cfg}}
    alertas = _regras(p, historico, outros_precos_ean, cfg_promo, irmaos, oficial, mesmo_modelo)
    for a in alertas:
        a.nivel = "promocao"
    return alertas


def _regras(
    p: Produto,
    historico: list[float],
    outros_precos_ean: list[tuple[str, float]],
    cfg: dict,
    irmaos: list[float] | None = None,
    oficial: tuple[str, float] | None = None,
    mesmo_modelo: list[tuple[str, float]] | None = None,
) -> list[Alerta]:
    """
    historico: preços anteriores do mesmo produto (mais antigo -> mais recente), sem o atual
    outros_precos_ean: [(loja, preço)] do mesmo EAN noutras lojas
    irmaos: preços atuais de outras versões do mesmo produto na mesma loja
            (outras cores, tamanhos ou capacidades), lidos na mesma varredura
    """
    alertas: list[Alerta] = []
    if p.preco <= 0:
        return alertas

    # 1) Queda brusca face ao histórico do próprio produto
    queda = cfg["queda_historico"]
    if len(historico) >= cfg["min_observacoes"]:
        normal = median(historico[-cfg["janela_historico"]:])
        # Se este preço (ou um mais baixo) já apareceu no histórico, é uma promoção que voltou,
        # não um erro (ex.: 40 € em saldo -> 89,99 € -> 40 € outra vez)
        ja_visto = min(historico) <= p.preco * 1.02
        if normal >= cfg["preco_minimo_produto"] and p.preco <= normal * (1 - queda) and not ja_visto:
            alertas.append(Alerta(p, f"preço caiu face à mediana recente ({len(historico)} leituras)", normal))

    # 2) Desconto enorme face ao preço de referência da própria loja (riscado / PVPR)
    if p.preco_referencia and p.preco_referencia >= cfg["preco_minimo_produto"]:
        limite = cfg["desconto_referencia"]
        # Jogos têm descontos legítimos muito grandes (fim de stock): exigir mais para ser "erro"
        if _JOGO.search(p.nome) and "desconto_referencia_jogos" in cfg:
            limite = max(limite, cfg["desconto_referencia_jogos"])
        if p.preco <= p.preco_referencia * (1 - limite):
            alertas.append(Alerta(p, "desconto muito alto face ao preço de referência da loja (riscado/PVPR)", p.preco_referencia))

    # 3) Muito mais barato do que o mesmo produto (EAN) noutra loja
    if outros_precos_ean:
        loja_ref, ref = min(outros_precos_ean, key=lambda x: x[1])
        if ref >= cfg["preco_minimo_produto"] and p.preco <= ref * (1 - cfg["diferenca_entre_lojas"]):
            alertas.append(Alerta(p, f"muito abaixo do preço na {loja_ref}", ref))

    # 4) Muito mais barato do que as outras versões do mesmo produto (funciona à 1.ª leitura)
    if irmaos and len(irmaos) >= cfg["min_irmaos"]:
        normal = median(irmaos)
        if normal >= cfg["preco_minimo_produto"] and p.preco <= normal * (1 - cfg["diferenca_irmaos"]):
            alertas.append(Alerta(p, f"muito abaixo das outras versões do mesmo produto ({len(irmaos)})", normal))

    # 5) Muito abaixo do preço mínimo oficial da Apple para este modelo (1.ª leitura)
    if oficial and "diferenca_oficial" in cfg:
        modelo, preco_oficial = oficial
        if p.preco <= preco_oficial * (1 - cfg["diferenca_oficial"]):
            alertas.append(Alerta(p, f"muito abaixo do preço oficial Apple ({modelo}, desde {preco_oficial:.0f} €)", preco_oficial))

    # 6) Muito abaixo do mesmo modelo noutras lojas (consolas, gráficas, CPUs, Apple)
    if mesmo_modelo and len(mesmo_modelo) >= cfg.get("min_lojas_modelo", 2) and "diferenca_modelo" in cfg:
        normal = median(v for _, v in mesmo_modelo)
        if normal >= cfg["preco_minimo_produto"] and p.preco <= normal * (1 - cfg["diferenca_modelo"]):
            lojas = ", ".join(sorted(l for l, _ in mesmo_modelo))
            alertas.append(Alerta(p, f"muito abaixo do mesmo modelo noutras lojas ({lojas})", normal))

    return alertas
