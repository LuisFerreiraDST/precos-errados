"""
Preços oficiais da Apple (apple.com/pt) como referência para todas as lojas.

A Apple Store mostra, para cada modelo, o preço mínimo ("Desde 1139 €"). Nenhuma
loja vende um iPhone/iPad/Mac/Watch NOVO muito abaixo desse valor, por isso um
preço bem abaixo é quase de certeza um erro, e isto vê-se logo na 1.ª leitura.
"""
from __future__ import annotations

import html as htmllib
import re

import requests

PAGINAS = ["buy-iphone", "buy-ipad", "buy-mac", "buy-watch"]
_FAMILIAS = r"(iPhone|iPad|MacBook|iMac|Mac|Apple Watch|Studio Display)"
# Palavras que, a seguir ao nome do modelo, indicam OUTRO modelo (ex.: "iPhone 17" vs "iPhone 17 Pro")
_VARIANTES = {"pro", "max", "plus", "mini", "ultra", "air", "se", "neo", "studio", "e"}
# Acessórios e usados não contam: uma capa "para iPhone 17" custa 20 € e não é um erro
_EXCLUIR = re.compile(
    r"\b(capa|capas|case|película|pelicula|vidro temperado|protetor|protector|cabo|carregador|adaptador|bracelete|"
    r"correia|suporte|bateria|stylus|caneta|teclado para|mochila|bolsa|sleeve|dock|hub|recondic\w*|(?:gr?a?r?de|garde)\s*[abc]\+?|como novo|semi-?novo|refurbished|"
    r"reacondicionad\w*|usado|usada|outlet|grade [abc]|compatível|compativel|para iphone|para ipad|p/|"
    r"monitor|docking|dock|hub|base|disco|ssd|rato|auscultador\w*|coluna|película|filtro|benq|samsung|lg|dell|"
    r"satechi|belkin|anker|logitech|ugreen|baseus|spigen|otterbox)\b",
    re.I,
)


def _normalizar(t: str) -> str:
    t = htmllib.unescape(t).replace("\xa0", " ").lower()
    t = re.sub(r"[\"'’”“()\[\],/|+-]", " ", t)
    return " ".join(t.split())


def precos_oficiais(sessao: requests.Session | None = None) -> dict[str, float]:
    """{'iphone 17': 1139.0, 'iphone 18 pro': 1499.0, ...}. Vazio se a Apple não responder."""
    s = sessao or requests.Session()
    precos: dict[str, float] = {}
    for pagina in PAGINAS:
        try:
            r = s.get(f"https://www.apple.com/pt/shop/{pagina}", timeout=30,
                      headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "pt-PT,pt;q=0.9"})
            r.raise_for_status()
        except requests.RequestException as e:
            print(f"  [apple] {pagina}: {e}")
            continue
        texto = htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))).replace("\xa0", " ")
        for nome, valor in re.findall(r"([^€]{3,80}?)\s+Veja mais de perto\s+Desde\s+([\d.]+(?:,\d+)?)\s*€", texto):
            # fica com o texto a partir da última família (limpa "Compre NOVO ..." e lixo anterior)
            pos = [m.start() for m in re.finditer(_FAMILIAS, nome)]
            if not pos:
                continue
            nome = nome[pos[0] if " e " in nome[pos[0]:] else pos[-1]:]
            preco = float(valor.replace(".", "").replace(",", "."))
            for modelo in re.split(r"\s+e\s+", nome):  # "iPhone 18 Pro e iPhone 18 Pro Max"
                chave = _normalizar(modelo)
                if chave and (chave not in precos or preco < precos[chave]):
                    precos[chave] = preco
    return precos


def modelo_apple(nome: str, oficiais: dict[str, float], chip_minimo_mac: int = 5) -> str | None:
    """Devolve a chave do modelo oficial que corresponde ao nome do produto, ou None.

    Nos Mac, o "desde" da Apple é o do chip atual; as lojas ainda vendem chips anteriores
    (M2, M3...) bem mais baratos, por isso Macs com chip abaixo de chip_minimo_mac não contam.
    """
    if not oficiais or _EXCLUIR.search(nome):
        return None
    n = _normalizar(nome)
    if re.search(r"\b(macbook|imac|mac mini|mac studio)\b", n):
        chips = [int(c) for c in re.findall(r"\bm(\d{1,2})(?:\s?(?:pro|max|ultra))?\b", n)]
        if chips and max(chips) < chip_minimo_mac:
            return None
    melhor = None
    for chave in oficiais:
        for m in re.finditer(r"(?<!\w)" + re.escape(chave) + r"(?!\w)", n):
            seguinte = n[m.end():].split()[:1]
            if seguinte and seguinte[0] in _VARIANTES:
                continue  # "iphone 17" dentro de "iphone 17 pro" não conta
            if melhor is None or len(chave) > len(melhor):
                melhor = chave
    return melhor
