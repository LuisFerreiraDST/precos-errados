"""Relatório de preços de tecnologia (python monitor.py relatorio).

Lê a base de dados local, procura preços fora do normal por 4 métodos (mesmo modelo
noutras lojas, preço riscado, outras versões, preço oficial Apple), calcula onde o
mesmo produto está mais barato e gera uma página HTML que abre no browser."""
import json
import re

import sqlite3
import webbrowser
from datetime import date
from pathlib import Path
from collections import defaultdict
from statistics import median

from apple import modelo_apple, precos_oficiais  # noqa: E402
from modelos import chave_modelo  # noqa: E402
from monitor import chave_grupo  # noqa: E402
from lojas import Produto  # noqa: E402
from deteccao import _JOGO, pontuar  # noqa: E402

LOJAS = {"worten": "Worten", "radiopopular": "Radio Popular", "globaldata": "Globaldata", "castro": "Castro", "auchan": "Auchan",
         "tek4life": "Tek4life", "darty": "Darty", "ldlc": "LDLC Espanha",
         "pcdiga": "PCDiga", "pccomponentes": "PCComponentes", "chip7": "Chip7", "novoatalho": "Novo Atalho",
         "logitech": "Logitech G", "samsung": "Samsung", "coolmod": "Coolmod", "mediamarkt": "MediaMarkt ES", "sprintersports": "Sport Zone",
         "inforpor": "Inforpor", "pcmontagens": "PCMontagens", "alientech": "Alientech", "redcomputer": "Redcomputer", "konig": "König",}
MODELO_HTML = Path(__file__).resolve().parent / "relatorio_modelo.html"
ACESSORIO = re.compile(
    r"\b(capa|case|pel[ií]cula|vidro|protetor|protector|cabo|carregador|adaptador|suporte|base|bolsa|estojo|skin|"
    r"bracelete|correia|stand|controlo remoto|comando para|para tv|para iphone|para ipad|para ps5|recondic\w*|(?:gr?a?r?de|garde)\s*[abc]\+?|como novo|semi-?novo|refurbished|"
    r"usad[oa]|outlet|caixa aberta|grade [abc]|tinteiro|toner|bateria|kit|pack|bundle)\b",
    re.I,
)
# tokens que parecem código mas não identificam um modelo
NAO_CODIGO = re.compile(
    r"^(\d+(gb|tb|mb|hz|mhz|ghz|w|mah|mm|cm|fps|ms|k|p|nits|dpi|rpm|v|a|kg|g|l|x)|ddr\d\w*|gddr\d\w*|gen\d|usb\w*|"
    r"rtx\d*|gtx\d*|rx\d*|wifi\d*|wi-fi\d*|bt\d*|hdmi\d*|m\.?2|pcie\d*|ipx\d|ip\d\d|lte|5g|4g|qled|oled|uhd|fhd|qhd|wqhd|"
    r"rgb\w*|i[3579]-?\d*|ryzen\d*|core\d*|win\d+|w\d\d|x\d+|\d+x\d+|a\d{2}|m\d|v\d|s\d+|g\d)$",
    re.I,
)


TIPOS = [
    ("pc", r"^(pc|desktop|computador|neo-?pc|mini pc|all.in.one)"), ("portatil", r"^(port[aá]til|laptop|notebook|macbook)"),
    ("gpu", r"^(gr[aá]fica|placa gr[aá]fica)"), ("cpu", r"^processador"), ("monitor", r"^monitor"), ("tv", r"^(tv|televisor|smart tv)"),
    ("smartphone", r"^(smartphone|telem[oó]vel|iphone|apple iphone)"), ("tablet", r"^(tablet|ipad|apple ipad)"),
    ("consola", r"^consola"), ("rato", r"^rato"), ("teclado", r"^teclado"), ("audio", r"^(headset|auscultador|auricular|coluna|soundbar|barra de som)"),
    ("relogio", r"^(smartwatch|rel[oó]gio|apple watch)"), ("ssd", r"^(ssd|disco)"), ("ram", r"^(mem[oó]ria|kit)"),
]


def tipo(nome):
    n = nome.strip().lower()
    for t, rx in TIPOS:
        if re.match(rx, n):
            return t
    return n.split(" ")[0] if n else ""


def codigos(nome):
    out = set()
    for t in re.findall(r"(?<![\w-])[A-Za-z0-9]{5,}(?![\w-])", nome):  # sem hífen: "18-Core" não é um código
        t = t.lower()
        if len(t) < 5 or not re.search(r"\d", t) or not re.search(r"[a-z]", t) or NAO_CODIGO.match(t):
            continue
        if re.fullmatch(r"\d+[a-z]{1,2}", t):  # 1000w, 2560p...
            continue
        out.add(t)
    return out


def analisar(db: sqlite3.Connection) -> dict:
    rows = db.execute(
        """SELECT p.loja, p.url, p.nome, pc.preco, pc.preco_referencia, pc.quando FROM produtos p
           JOIN precos pc ON pc.url = p.url
           WHERE pc.quando = (SELECT MAX(quando) FROM precos WHERE url = p.url) AND p.loja IN (%s)"""
        % ",".join(f"'{l}'" for l in LOJAS)
    ).fetchall()
    def hora(q):  # "2026-12-11T16:58:..." UTC -> "11/12 16:58" na hora local do computador
        from datetime import datetime
        try:
            return datetime.fromisoformat(q).astimezone().strftime("%d/%m %H:%M")
        except ValueError:
            return ""
    from monitor import CONFIG_PADRAO
    excluir = re.compile(CONFIG_PADRAO["excluir_produtos"], re.I)  # jogos Xbox/Switch fora
    prods = [dict(loja=l, url=u, nome=n or "", preco=pr, ref=ref, lido=hora(q)) for l, u, n, pr, ref, q in rows
             if pr and pr > 0 and not excluir.search(n or "")]
    por_loja = defaultdict(int)
    for p in prods:
        por_loja[LOJAS[p["loja"]]] += 1
    achados = []

    def junta(p, metodo, normal, detalhe, comparados=None, mm=None, oficial=None):
        desc = 1 - p["preco"] / normal
        achados.append(dict(loja=LOJAS[p["loja"]], nome=p["nome"], url=p["url"].split("#")[0], preco=round(p["preco"], 2), lido=p["lido"],
                            normal=round(normal, 2), desconto=round(desc, 3), metodo=metodo, detalhe=detalhe,
                            comparados=comparados or [], _p=p, _mm=mm, _of=oficial))

    # 1) Mesmo modelo noutras lojas: código de modelo no nome + chave de modelos.py
    oficiais = precos_oficiais()
    grupos = defaultdict(list)
    for p in prods:
        if ACESSORIO.search(p["nome"]) or p["preco"] < 30:
            continue
        for c in codigos(p["nome"]):
            grupos["cod:" + tipo(p["nome"]) + ":" + c].append(p)  # só compara o mesmo tipo de produto
        k = chave_modelo(p["nome"], oficiais)
        if k:
            grupos["mod:" + k].append(p)
    vistos = set()
    for chave, g in grupos.items():
        lojas = {p["loja"] for p in g}
        if len(lojas) < 2:
            continue
        # Um código verdadeiro identifica poucos produtos; se aparece em muitos é uma especificação
        if chave.startswith("cod:") and max(sum(1 for p in g if p["loja"] == l) for l in lojas) > 6:
            continue
        for p in g:
            outros = {}
            for o in g:
                if o["loja"] != p["loja"]:
                    outros[o["loja"]] = min(outros.get(o["loja"], 1e12), o["preco"])
            if len(outros) < 2:  # com uma só loja de comparação não se sabe qual está fora
                continue
            ref = median(outros.values())
            if p["preco"] <= ref * 0.70 and (p["url"], "loja") not in vistos:
                vistos.add((p["url"], "loja"))
                comp = [f"{LOJAS[l]}: {v:.2f} €" for l, v in sorted(outros.items(), key=lambda x: x[1])]
                junta(p, "Mesmo modelo noutras lojas", ref, f"modelo {chave.split(':')[-1].upper()}", comp,
                      mm=list(outros.items()))

    # Diferenças entre lojas (informativo): mesmo modelo em 2+ lojas, maior distância entre a mais barata e a mais cara
    diferencas, ja = [], set()
    for chave, g in grupos.items():
        melhor = {}
        for p in g:
            if p["loja"] not in melhor or p["preco"] < melhor[p["loja"]]["preco"]:
                melhor[p["loja"]] = p
        if len(melhor) < 2 or (chave.startswith("cod:") and max(sum(1 for p in g if p["loja"] == l) for l in melhor) > 6):
            continue
        ordem = sorted(melhor.values(), key=lambda p: p["preco"])
        barato, caro = ordem[0], ordem[-1]
        dif = 1 - barato["preco"] / caro["preco"]
        ident = tuple(sorted(p["url"] for p in ordem))
        if dif >= 0.10 and ident not in ja:
            ja.add(ident)
            diferencas.append(dict(nome=barato["nome"], modelo=chave.split(":")[-1].upper(), diferenca=round(dif, 3),
                                   lojas=[dict(loja=LOJAS[p["loja"]], preco=round(p["preco"], 2), url=p["url"].split("#")[0], lido=p["lido"]) for p in ordem]))
    diferencas.sort(key=lambda d: -d["diferenca"])

    # Histórico de cada produto: se já esteve a este preço nas últimas leituras, o desconto é
    # permanente (ex.: rato a 59 € há uma semana com 206 € riscado) e não entra no relatório
    hist = defaultdict(list)
    for url, preco in db.execute("SELECT url, preco FROM precos ORDER BY quando"):
        hist[url].append(preco)

    def estavel(p):
        h = hist.get(p["url"], [])[:-1][-10:]  # leituras anteriores à atual
        return len(h) >= 3 and median(h) <= p["preco"] * 1.02

    # 2) Desconto face ao preço riscado / PVPR da própria loja
    for p in prods:
        if estavel(p):
            continue
        if p["ref"] and p["ref"] > p["preco"] and p["ref"] >= 40 and p["preco"] <= p["ref"] * (0.25 if _JOGO.search(p["nome"]) else 0.50) and not ACESSORIO.search(p["nome"]):
            junta(p, "Desconto face ao preço riscado", p["ref"], "preço riscado / PVPR da loja")

    # 3) Versão muito abaixo das outras versões do mesmo produto na mesma loja
    g2 = defaultdict(list)
    for p in prods:
        g2[chave_grupo(Produto(p["loja"], p["url"], p["nome"], p["preco"]))].append(p)
    for g in g2.values():
        if len(g) < 3:
            continue
        for p in g:
            outros = [o["preco"] for o in g if o is not p]
            ref = median(outros)
            if ref >= 40 and p["preco"] <= ref * 0.60 and not ACESSORIO.search(p["nome"]):
                junta(p, "Muito abaixo das outras versões", ref, f"{len(outros)} outras cores/versões")

    # 4) Apple abaixo do preço oficial
    for p in prods:
        m = modelo_apple(p["nome"], oficiais)
        if m and p["preco"] <= oficiais[m] * 0.70:
            junta(p, "Apple abaixo do preço oficial", oficiais[m], f"{m}, desde {oficiais[m]:.0f} € na apple.com/pt",
                  oficial=(m, oficiais[m]))

    # Um produto pode aparecer em vários métodos: fica o maior desconto, com os métodos todos
    por_url = {}
    for a in achados:
        k = a["url"]
        antigo = por_url.get(k)
        if antigo is None or a["desconto"] > antigo["desconto"]:
            metodos = set(antigo["metodos"]) if antigo else set()
            por_url[k] = {**a, "metodos": sorted(metodos | {a["metodo"]})}
            if antigo:
                por_url[k]["_mm"] = a["_mm"] or antigo["_mm"]
                por_url[k]["_of"] = a["_of"] or antigo["_of"]
        else:
            antigo["metodos"] = sorted(set(antigo["metodos"]) | {a["metodo"]})
            antigo["_mm"] = antigo["_mm"] or a["_mm"]
            antigo["_of"] = antigo["_of"] or a["_of"]
    # Nota 0-100 de cada achado (a mesma do monitor): junta histórico, outras lojas,
    # preço oficial e preço riscado, e baixa os "falsos descontos"
    for a in por_url.values():
        p = a.pop("_p")
        prod = Produto(p["loja"], p["url"], p["nome"], p["preco"], preco_referencia=p["ref"])
        nota, razoes, _ = pontuar(prod, hist.get(p["url"], [])[:-1], mesmo_modelo=a.pop("_mm"), oficial=a.pop("_of"))
        a["nota"], a["razoes"] = nota, razoes
    lista = sorted(por_url.values(), key=lambda a: (-a["nota"], -a["desconto"]))
    res = dict(
        produtos=len(prods), por_loja=dict(sorted(por_loja.items(), key=lambda x: -x[1])),
        grupos_multiloja=sum(1 for g in grupos.values() if len({p["loja"] for p in g}) >= 2),
        achados=lista, diferencas=diferencas[:40], n_diferencas=len(diferencas),
        por_metodo={m: sum(1 for a in lista if m in a["metodos"]) for m in
                    ["Mesmo modelo noutras lojas", "Desconto face ao preço riscado", "Muito abaixo das outras versões", "Apple abaixo do preço oficial"]},
    )
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    hoje = date.today()
    res["data"] = f"{hoje.day} de {meses[hoje.month - 1]} de {hoje.year}"
    return res


def resumo_telegram(res: dict, link: str | None) -> str:
    """Mensagem curta com os destaques do relatório."""
    jogo = re.compile(r"^\s*jogo\b", re.I)
    dest = [a for a in res["achados"] if not jogo.match(a["nome"])]
    conf = sorted([a for a in dest if any(m != "Desconto face ao preço riscado" for m in a["metodos"]) or a["preco"] >= 500],
                  key=lambda a: -a["preco"])[:5]
    linhas = [f"📊 Relatório de preços de tecnologia — {res['data']}",
              f"{res['produtos']} preços lidos em {len(res['por_loja'])} lojas · {len(res['achados'])} descontos fora do normal"]
    if conf:
        linhas.append("\nDestaques:")
        for a in conf:
            linhas.append(f"• {a['nota']}/100 -{a['desconto']:.0%} {a['nome'][:60]} — {a['loja']} {a['preco']:.2f} € (normal {a['normal']:.2f} €)")
    if res["diferencas"]:
        d = res["diferencas"][0]
        linhas.append(f"\nMaior diferença entre lojas: {d['nome'][:50]} — {d['lojas'][0]['loja']} {d['lojas'][0]['preco']:.2f} € vs "
                      f"{d['lojas'][-1]['loja']} {d['lojas'][-1]['preco']:.2f} €")
    if link:
        linhas.append(f"\nRelatório completo: {link}")
    return "\n".join(linhas)


def gerar(db: sqlite3.Connection, saida: Path, abrir: bool = True) -> Path:
    res = analisar(db)
    gerar.ultimo = res
    dados = json.dumps(res, ensure_ascii=False).replace("</", "<\\/")
    saida.write_text(MODELO_HTML.read_text(encoding="utf-8").replace("__DADOS__", dados), encoding="utf-8")
    print(f"Relatório: {res['produtos']} preços, {len(res['achados'])} descontos fora do normal -> {saida}")
    if abrir:
        webbrowser.open(saida.resolve().as_uri())
    return saida
