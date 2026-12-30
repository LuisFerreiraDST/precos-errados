"""
Reconhece o MESMO modelo em lojas diferentes, a partir do nome do produto.

Serve para a regra "muito abaixo do mesmo modelo noutras lojas": se uma PS5 Pro
custa ~800 € em quatro lojas e numa quinta aparece a 300 €, é quase de certeza um
erro, e isso vê-se logo na 1.ª leitura (desde que as outras lojas já tenham sido lidas).

Só reconhece famílias onde o preço é parecido entre lojas e marcas: consolas,
placas gráficas (chip + memória), processadores e Apple (modelo + capacidade).
Acessórios, jogos, packs e PCs/portáteis "com RTX 5070" ficam de fora de propósito.
"""
from __future__ import annotations

import re
import unicodedata

from apple import modelo_apple

# Palavras que indicam acessório, jogo, usado ou pack: o preço não é comparável
_EXCLUIR = re.compile(
    r"\b(capa|case|pelicula|vidro|protetor|cabo|carregador|adaptador|suporte|base|stand|comando|controller|"
    r"dualsense|joy[- ]?con|headset|auscultador\w*|volante|jogo|game|cartao|gift|bolsa|mala|mochila|skin|"
    r"autocolante|recondic\w*|(?:gr?a?r?de|garde)\s*[abc]\+?|como novo|semi-?novo|refurbished|usad[oa]|outlet|grade [abc]|caixa aberta|reacondicionad\w*|renovad[oa]|reformad[oa]s?|compativel|"
    r"para|p/|refrigerador|ventoinha|cooler|dissipador|kit|pack|bundle|\+)\b|\+",
    re.I,
)
# Computadores completos: "PC Gaming ... RTX 5070" não é uma placa gráfica
_COMPUTADOR = re.compile(r"\b(pc|portatil|desktop|computador|laptop|notebook|torre|all in one|aio|mini pc)\b", re.I)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    t = t.replace("®", " ").replace("™", " ")
    t = re.sub(r"[^a-z0-9+/ ]+", " ", t)
    return " ".join(t.split())


def _capacidade(n: str) -> str | None:
    """A maior capacidade do nome (o armazenamento; a RAM, se aparecer, é menor)."""
    valores = [(int(v) * (1024 if u == "tb" else 1), f"{v}{u}") for v, u in re.findall(r"\b(\d+)\s?(gb|tb)\b", n)]
    return max(valores)[1] if valores else None


def _consola(n: str) -> str | None:
    # Só a consola em si: "Câmara Nintendo Switch 2" ou "Comando PS5" não contam
    if not re.search(r"\b(consola|console)\b", n):
        return None
    if re.search(r"\bps5\b|playstation ?5", n):
        if "portal" in n:
            return "playstation portal"
        tipo = "pro" if re.search(r"\bpro\b", n) else ("digital" if re.search(r"digital|digit", n) else "standard")
        return f"ps5 {tipo}"
    if re.search(r"\bswitch ?2\b", n) and "nintendo" in n or re.search(r"\bconsola\b.*\bswitch ?2\b", n):
        return "nintendo switch 2"
    if re.search(r"\bswitch\b", n) and "oled" in n:
        return "nintendo switch oled"
    if re.search(r"\bxbox series x\b", n):
        return "xbox series x" + (" digital" if "digital" in n else "")
    if re.search(r"\bxbox series s\b", n):
        return "xbox series s " + (_capacidade(n) or "")
    if re.search(r"\bsteam deck\b", n):
        return "steam deck " + ("oled " if "oled" in n else "") + (_capacidade(n) or "")
    if re.search(r"\brog ally\b", n):
        return "rog ally " + ("x" if re.search(r"\bally x\b", n) else "")
    return None


def _grafica(n: str) -> str | None:
    if _COMPUTADOR.search(n):
        return None
    m = re.search(r"\b(rtx|rx|arc)\s?(\d{3,4})\s?(ti super|ti|super|xtx|xt|gre)?\b", n)
    if not m:
        return None
    mem = re.search(r"\b(\d{1,2})\s?gb\b", n)
    if not mem:
        return None
    sufixo = f" {m.group(3)}" if m.group(3) else ""
    return f"gpu {m.group(1)} {m.group(2)}{sufixo} {mem.group(1)}gb"


def _processador(n: str) -> str | None:
    if _COMPUTADOR.search(n):
        return None
    m = re.search(r"\bryzen\s?([3579])\s?(\d{4}x3d|\d{4}x|\d{4}g|\d{4})\b", n)
    if m:
        return f"cpu ryzen {m.group(1)} {m.group(2)}"
    m = re.search(r"\b(?:core\s?)?(?:ultra\s?([579])\s?(\d{3}k[f]?|\d{3}))\b", n)
    if m and "intel" in n:
        return f"cpu intel ultra {m.group(1)} {m.group(2)}"
    m = re.search(r"\bi([3579])[\s-]?(1[2-4]\d{3}k?f?)\b", n)
    if m and "intel" in n:
        return f"cpu intel i{m.group(1)} {m.group(2)}"
    return None


def chave_modelo(nome: str, oficiais_apple: dict[str, float] | None = None, chip_minimo_mac: int = 5) -> str | None:
    """Chave comum a lojas diferentes para o mesmo modelo, ou None se não for reconhecido."""
    n = _norm(nome)
    if not n or _EXCLUIR.search(n):
        return None
    if oficiais_apple:
        m = modelo_apple(nome, oficiais_apple, chip_minimo_mac)
        if m and not m.startswith(("mac", "imac", "studio")):
            # Macs ficam de fora: a mesma designação cobre configurações muito diferentes
            # (RAM/disco/chip); para eles basta a regra do preço oficial Apple
            cap = _capacidade(n)
            # iPhone/iPad: a capacidade muda muito o preço; sem ela não comparamos
            if m.startswith(("iphone", "ipad")) and not cap:
                return None
            celular = " cellular" if re.search(r"cellular|5g|lte", n) and m.startswith("ipad") else ""
            # iPad: o chip distingue gerações com preços muito diferentes (Air M2 vs Air M4)
            chip = ""
            if m.startswith("ipad"):
                c = re.search(r"\b(m\d|a\d{2})\b", n)
                chip = f" {c.group(1)}" if c else ""
            return f"apple {m}{chip}{' ' + cap if cap else ''}{celular}"
    return _consola(n) or _grafica(n) or _processador(n)
