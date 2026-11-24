"""Regras que decidem se um preço parece um erro a favor do comprador."""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from lojas import Produto


@dataclass
class Alerta:
    produto: Produto
    motivo: str
    preco_normal: float | None  # preço com que se compara

    @property
    def desconto(self) -> float | None:
        if not self.preco_normal:
            return None
        return 1 - self.produto.preco / self.preco_normal


def avaliar(p: Produto, historico: list[float], outros_precos_ean: list[tuple[str, float]], cfg: dict) -> list[Alerta]:
    """
    historico: preços anteriores do mesmo produto (mais antigo -> mais recente), sem o atual
    outros_precos_ean: [(loja, preço)] do mesmo EAN noutras lojas
    """
    alertas: list[Alerta] = []
    if p.preco <= 0:
        return alertas
    if p.preco < cfg.get("preco_minimo_produto", 0) and not historico:
        return alertas

    # 1) Queda brusca face ao histórico do próprio produto
    queda = cfg["queda_historico"]
    if len(historico) >= cfg["min_observacoes"]:
        normal = median(historico[-cfg["janela_historico"]:])
        if normal >= cfg["preco_minimo_produto"] and p.preco <= normal * (1 - queda):
            alertas.append(Alerta(p, f"preço caiu face à mediana recente ({len(historico)} leituras)", normal))

    # 2) Desconto enorme face ao preço de referência da própria loja (PVPR)
    if p.preco_referencia and p.preco_referencia >= cfg["preco_minimo_produto"]:
        if p.preco <= p.preco_referencia * (1 - cfg["desconto_referencia"]):
            alertas.append(Alerta(p, "desconto muito alto face ao PVPR da loja", p.preco_referencia))

    # 3) Muito mais barato do que o mesmo produto (EAN) noutra loja
    if outros_precos_ean:
        loja_ref, ref = min(outros_precos_ean, key=lambda x: x[1])
        if ref >= cfg["preco_minimo_produto"] and p.preco <= ref * (1 - cfg["diferenca_entre_lojas"]):
            alertas.append(Alerta(p, f"muito abaixo do preço na {loja_ref}", ref))

    return alertas
