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
    pontuacao: int | None = None   # 0-100: quão boa é a oportunidade, juntando todas as provas
    razoes: list[str] | None = None
    preco_justo: float | None = None
    id: int | None = None                 # linha na tabela alertas (botões do Telegram)
    confirmado: str | None = None         # confirmar.Confirmacao.estado
    nota_confirmacao: str | None = None
    minimo_30d: float | None = None       # "mínimo dos últimos 30 dias" declarado pela loja

    @property
    def desconto(self) -> float | None:
        if not self.preco_normal:
            return None
        return 1 - self.produto.preco / self.preco_normal


_JOGO = re.compile(
    r"^\s*jogo\b|\bjogo (ps[45]|switch|xbox|pc)\b|"
    # Darty e outras: "Título - PS5" (mas não consolas, comandos ou acessórios)
    r"^(?!.*\b(?:consola|comando|controlador|dualsense|auscultador|headset|carregador|base|capa|volante|cart[aã]o)\b).*\s[-–]\s*(?:ps[45]|playstation\s*[45]|pc|nintendo\s+switch(?:\s*2)?|switch(?:\s*2)?|xbox(?:\s+series\s+[xs]|\s+one)?)\s*$",
    re.I,
)

# Limites do nível "promoção forte" (o nível "erro" usa os valores normais do config)
_CHAVES_PROMO = {
    "queda_historico": "promo_queda_historico",
    "desconto_referencia": "promo_desconto_referencia",
    "desconto_referencia_jogos": "promo_desconto_referencia_jogos",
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


# --------------------------------------------------------------------- Pontuação
def pontuar(
    p: Produto,
    historico: list[float],
    outros_precos_ean: list[tuple[str, float]] | None = None,
    irmaos: list[float] | None = None,
    oficial: tuple[str, float] | None = None,
    mesmo_modelo: list[tuple[str, float]] | None = None,
    cfg: dict | None = None,
) -> tuple[int, list[str], float | None]:
    """Junta todas as provas num "preço justo" ponderado e dá uma nota de 0 a 100.

    Cada fonte vale consoante a confiança que merece:
      - histórico do próprio produto (vale mais quanto mais leituras tiver);
      - o mesmo modelo noutras lojas e o mesmo EAN noutra loja;
      - o preço oficial da Apple;
      - outras versões do mesmo produto (cores/capacidades), que valem pouco;
      - o preço riscado/PVPr da loja, que vale pouco porque muitas vezes é inventado.
        Se o histórico mostra que o produto já se vendeu perto desse preço, o desconto é
        real e o riscado passa a valer muito; se nunca esteve lá perto, é "falso desconto".
    A nota sobe com o desconto face ao preço justo, com a confiança (quantas fontes
    concordam), por ser o mínimo de sempre, por ser a loja mais barata e pela poupança
    em euros. Devolve (nota, razões, preço justo)."""
    cfg = cfg or {}
    fontes: list[tuple[float, float, str]] = []   # (preço, peso, descrição)
    razoes: list[str] = []

    if historico:
        recentes = historico[-cfg.get("janela_historico", 10):]
        peso = min(1.0, len(historico) / 5)
        fontes.append((median(recentes), peso, f"mediana do próprio histórico ({len(historico)} leituras)"))
    if mesmo_modelo:
        valores = [v for _, v in mesmo_modelo]
        fontes.append((median(valores), 1.0 if len(valores) >= 2 else 0.6, f"mesmo modelo noutras lojas ({len(valores)})"))
    if outros_precos_ean:
        loja, v = min(outros_precos_ean, key=lambda x: x[1])
        fontes.append((v, 0.9, f"mesmo EAN na {loja}"))
    if oficial:
        fontes.append((oficial[1], 0.8, f"preço oficial Apple ({oficial[0]})"))
    if irmaos and len(irmaos) >= 2:
        fontes.append((median(irmaos), 0.35, f"outras versões ({len(irmaos)})"))

    falso = False
    ref = p.preco_referencia
    if ref and ref > p.preco:
        if historico and max(historico) >= ref * 0.9:
            fontes.append((ref, 0.8, "preço riscado (já esteve mesmo a esse preço)"))
            razoes.append("o preço riscado é real: já se vendeu a esse valor")
        elif len(historico) >= 3:
            falso = True
            fontes.append((ref, 0.1, "preço riscado (nunca visto a esse valor)"))
            razoes.append(f"falso desconto: nunca o vimos a {ref:.0f} € (máximo {max(historico):.0f} €)")
        else:
            fontes.append((ref, 0.3, "preço riscado/PVPr da loja"))

    if not fontes:
        return 0, ["sem termo de comparação"], None
    peso_total = sum(w for _, w, _ in fontes)
    justo = sum(v * w for v, w, _ in fontes) / peso_total
    desconto = 1 - p.preco / justo if justo > 0 else 0
    if desconto <= 0:
        return 0, razoes + [f"não está abaixo do preço justo ({justo:.2f} €)"], justo

    # Fontes que, sozinhas, também mostram um desconto de pelo menos 15%
    concordam = [d for v, w, d in fontes if w >= 0.3 and p.preco <= v * 0.85]
    confianca = min(1.0, peso_total / 1.8)
    nota = min(100.0, desconto * 130) * (0.55 + 0.45 * confianca)
    if len(concordam) >= 2:
        nota += 6
        razoes.insert(0, "várias fontes concordam: " + "; ".join(concordam[:3]))
    elif concordam:
        razoes.insert(0, "abaixo de: " + concordam[0])
    if len(historico) >= 3 and p.preco < min(historico) * 0.99:
        nota += 8
        razoes.append(f"mínimo de sempre (antes {min(historico):.2f} €)")
    lojas = [v for _, v in (mesmo_modelo or [])] + [v for _, v in (outros_precos_ean or [])]
    if lojas and p.preco < min(lojas) * 0.97:
        nota += 4
        razoes.append("a loja mais barata")
    poupanca = justo - p.preco
    nota += min(8.0, poupanca / 25)
    if falso and not concordam:
        nota *= 0.6   # só o riscado inventado sustenta o desconto
    so_riscado = all("riscado" in d for _, _, d in fontes)
    if so_riscado and not falso:
        nota *= 0.75  # nada confirma o riscado (1.ª leitura, sem outras lojas): vale menos
        razoes.append("só o preço riscado da loja (ainda sem histórico nem outras lojas)")
    razoes.append(f"poupa ~{poupanca:.0f} € face ao preço justo ({justo:.2f} €)")
    return int(max(0, min(100, round(nota)))), razoes, justo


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
    nota, razoes, justo = pontuar(p, historico, outros_precos_ean, irmaos, oficial, mesmo_modelo, cfg)

    def com_nota(lista: list[Alerta]) -> list[Alerta]:
        for a in lista:
            a.pontuacao, a.razoes, a.preco_justo = nota, razoes, justo
        return lista

    alertas = com_nota(_regras(p, historico, outros_precos_ean, cfg, irmaos, oficial, mesmo_modelo))
    if cfg.get("detetar_enganos", True):
        import imputacao
        alertas = imputacao.aplicar(alertas, p, historico, outros_precos_ean, irmaos, oficial, mesmo_modelo,
                                    nota, razoes, justo, cfg)
        if any(a.motivo.startswith("✍️") and a.nivel == "erro" for a in alertas):
            return alertas  # engano de escrita claro: é erro, sem mais filtros
        if alertas:
            nota = alertas[0].pontuacao or nota
            razoes = alertas[0].razoes or razoes
    if alertas:
        # Um "erro" que só se apoia no preço riscado e cuja nota é baixa (falso desconto,
        # ou nada mais o confirma) desce a promoção em vez de tocar o alarme
        so_riscado = all("referência da loja" in a.motivo for a in alertas)
        enorme = p.preco_referencia and p.preco <= p.preco_referencia * 0.15  # -85% ou mais: toca sempre
        if so_riscado and not enorme and nota < cfg.get("pontuacao_minima_erro_riscado", 60):
            for a in alertas:
                a.nivel = "promocao"
            return alertas if nota >= cfg.get("pontuacao_minima_promocao", 35) else []
        return alertas
    if not cfg.get("avisar_promocoes"):
        return alertas
    cfg_promo = {**cfg, **{k: cfg[v] for k, v in _CHAVES_PROMO.items() if v in cfg}}
    alertas = com_nota(_regras(p, historico, outros_precos_ean, cfg_promo, irmaos, oficial, mesmo_modelo))
    for a in alertas:
        a.nivel = "promocao"
    if alertas and cfg.get("detetar_enganos", True):
        import imputacao
        alertas = imputacao.aplicar(alertas, p, historico, outros_precos_ean, irmaos, oficial, mesmo_modelo,
                                    nota, razoes, justo, cfg)
        nota = alertas[0].pontuacao or nota
    # Promoções fracas (nota baixa) não entram no resumo: menos ruído
    if alertas and nota < cfg.get("pontuacao_minima_promocao", 35):
        return []
    # Nota muito alta sem regra disparada (várias fontes a apontar para baixo): também conta
    if not alertas and nota >= cfg.get("pontuacao_promocao_sem_regra", 70) and justo:
        alertas = com_nota([Alerta(p, "várias fontes indicam um preço bem abaixo do normal", justo, "promocao")])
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
