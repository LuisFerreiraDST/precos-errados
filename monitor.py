#!/usr/bin/env python3
"""
Monitor de preços "errados" (a favor do comprador) na Worten, Radio Popular e Fnac.

Comandos:
  python monitor.py adicionar URL [URL ...]          junta produtos à lista de vigilância
  python monitor.py descobrir-worten tv iphone ...   procura produtos Worten no sitemap por palavras
  python monitor.py descobrir-rp [URL_PAGINA ...]     junta produtos ligados a páginas da Radio Popular
  python monitor.py verificar                        lê preços, guarda histórico e envia avisos
  python monitor.py listar                           mostra produtos vigiados e último preço
  python monitor.py testar-aviso                     envia uma mensagem de teste
"""
from __future__ import annotations

import historico as historia  # resumo diário (o nome "historico" é usado para listas de preços)
import argparse
import json
import os
import random
import re
import sqlite3
import sys
import time
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

from deteccao import Alerta, avaliar
from lojas import ErroLeitura, LEITORES, Produto, ler_produto
from notificar import enviar, enviar_avaria, enviar_desejos, enviar_resumo

PASTA = Path(__file__).resolve().parent
from dados import DADOS, preparar  # noqa: E402  (dados do utilizador, fora da pasta do programa)
CONFIG_PADRAO = {
    "base_dados": "precos.db",
    "pausa_segundos": 4.0,            # espera entre pedidos à mesma loja (seja simpático)
    "queda_historico": 0.45,          # alerta se cair >= 45% face à mediana recente
    "desconto_referencia_jogos": 0.85,  # jogos: possível erro só a partir de -85%
    "desconto_referencia": 0.65,      # alerta se >= 65% abaixo do preço riscado / PVPR
    "diferenca_entre_lojas": 0.50,    # alerta se >= 50% abaixo de outra loja (mesmo EAN)
    "min_observacoes": 1,             # leituras anteriores para a regra do histórico
    "diferenca_irmaos": 0.50,         # alerta se >= 50% abaixo das outras cores/tamanhos/versões
    "min_irmaos": 2,                  # nº mínimo de outras versões para comparar
    # Nível "promoção forte": limites mais baixos, enviados num resumo no fim de cada leitura
    "avisar_promocoes": True,
    "promo_queda_historico": 0.30,
    "promo_desconto_referencia": 0.50,
    "promo_diferenca_entre_lojas": 0.35,
    "promo_diferenca_irmaos": 0.35,
    "horas_entre_promocoes_repetidas": 720,  # a mesma promoção só volta a aparecer ao fim de 30 dias
    "max_promocoes_resumo": 25,
    "promo_desconto_referencia_jogos": 0.75,  # jogos: saldos de 50-60% são normais
    # Nota 0-100 de cada oportunidade (deteccao.pontuar): junta histórico, outras lojas,
    # preço oficial e preço riscado, e deteta "falsos descontos"
    "pontuacao_minima_promocao": 35,       # promoções abaixo disto não entram no resumo
    "pontuacao_minima_erro_riscado": 60,   # "erro" só pelo riscado precisa disto, senão desce a promoção
    "pontuacao_promocao_sem_regra": 70,    # nota muito alta entra no resumo mesmo sem regra
    # Preço oficial Apple (apple.com/pt) como referência para iPhone/iPad/Mac/Watch em todas as lojas
    "diferenca_oficial": 0.45,        # possível erro se >= 45% abaixo do "desde" oficial do modelo
    "promo_diferenca_oficial": 0.25,  # promoção forte se >= 25% abaixo
    "apple_chip_minimo_mac": 5,       # Macs com chip anterior (M1–M4) não são comparados
    # Mesmo modelo noutras lojas (consolas, placas gráficas, processadores, Apple com capacidade)
    "diferenca_modelo": 0.45,         # possível erro se >= 45% abaixo da mediana das outras lojas
    "promo_diferenca_modelo": 0.25,   # promoção forte se >= 25% abaixo
    "min_lojas_modelo": 2,            # nº mínimo de outras lojas com o mesmo modelo
    "min_dias_mediana_modelo": 3,     # ou dias de mediana guardada (tabela estatisticas) para comparar
    "horas_validade_modelo": 48,      # só conta preços lidos nas últimas 48 h
    # Aviso de avaria: categoria que passou a dar 0 produtos (a loja mudou o site ou bloqueou)
    "dias_historico": 365,            # leituras completas guardadas 1 ano (o resumo diário fica 3 anos)
    "avisar_avarias": True,
    "sinal_de_vida_diario": True,
    # Lista de desejos: alvo automático = mediana de 30 dias (todas as lojas) menos o desconto
    "desejos_automaticos": True,
    "desejos_desconto": 0.20,         # bom desconto: 20% abaixo do habitual (roupa: 0.50 no desejos.toml)
    "desejos_dias_historico": 30,
    "desejos_abaixo_minimo": 0.05,    # e pelo menos 5% abaixo do mais barato visto nos 30 dias
    "desejos_dias_minimos": 5,        # dias com leituras antes de trocar o alvo fixo pelo automático     # uma mensagem por dia a dizer que o monitor está a correr
    "hora_sinal_de_vida": 9,          # a partir desta hora (hora do computador)
    "horas_entre_avisos_avaria": 24,
    "janela_historico": 10,
    "preco_minimo_produto": 30.0,     # ignora produtos baratos (evita ruído)
    "horas_entre_alertas_repetidos": 720,   # o mesmo produto ao mesmo preço só avisa uma vez em 30 dias
    "min_leituras_estavel": 3,        # com 3+ leituras ao mesmo preço (ou abaixo), deixa de avisar
    "max_paginas": 10,                # páginas de listagem por categoria (Worten: 48 produtos/página)
    "chromium_executavel": "",
    "tamanhos": [],                   # ex.: ["M", "L", "30", "32", "40", "41"]; vazio = todos
    "genero": "ambos",                # roupa: "homem", "mulher" ou "ambos"
    # Produtos ignorados em tudo (avisos, desejos, relatório): expressão sobre o nome
    # jogos de Xbox e Switch fora ("Jogo Xbox ..." ou, na Darty, "Título - Nintendo Switch 2")
    "excluir_produtos": r"^\s*jogos?\s+(?:para\s+)?(?:xbox|switch|nintendo)|^(?!.*\b(?:consola|comando|controlador|auscultador|headset|carregador|base|capa)\b).*\s[-–]\s*(?:nintendo\s+)?(?:switch(?:\s*2)?|xbox(?:\s+(?:series\s+[xs]|one))?)\s*$",
    # Partilha computador <-> cloud (ramo "dados" do repositório GitHub)
    # Roupa: só descontos muito grandes (os saldos de 50-60% são normais e dariam avisos a mais)
    "moda_desconto_referencia": 0.80,          # possível erro: >= 80% abaixo do preço riscado
    "moda_promo_desconto_referencia": 0.70,    # promoção forte: >= 70% abaixo do preço riscado
    "moda_queda_historico": 0.65,
    "moda_promo_queda_historico": 0.55,
    "moda_diferenca_irmaos": 0.65,
    "moda_promo_diferenca_irmaos": 0.55,        # caminho para o Chromium, se o Playwright não o encontrar
    # Confirmação na página do produto antes de avisar (confirmar.py)
    "confirmar_na_pagina": True,
    "lojas_em_paralelo": 3,           # lojas lidas ao mesmo tempo (cada uma ao ritmo normal); 1 = uma de cada vez
    "categorias_quentes": r"outlet|ofertas|placas gr[aá]ficas|port[aá]teis|apple|iphone|ipad|\bmac|playstation",  # ronda rápida
    "ronda_rapida_paginas": 2,
    "so_erros_tocam": True,           # só os possíveis erros fazem som no telemóvel
    "comunidades": True,              # avisos do Chollometro e Blogdechollos (RSS público)
    "detetar_enganos": True,          # vírgula no sítio errado, algarismo a menos, preço de marcação...
    "confirmar_promocoes_top": 12,        # promoções do resumo confirmadas (as de melhor nota)
    "max_confirmacoes_por_procura": 40,
    # Campanhas (Black Friday, saldos, Prime Day): quando metade da loja desce, os limites sobem
    "campanha_fracao_descidas": 0.20,     # >= 20% dos produtos da loja desceram >= 15% desde a última leitura
    "campanha_min_produtos": 40,
    "campanha_dias": 3,                   # a campanha conta durante 3 dias depois de detetada
    "campanha_periodos": ["11-20:12-02", "12-26:01-31", "07-01:07-20"],  # Black Friday, saldos de inverno, Prime Day/saldos de verão
    "campanha_extra_pontuacao": 15,       # em campanha: promoções precisam de mais 15 pontos de nota
    "campanha_erro_minimo": 75,           # em campanha: "erro" precisa de nota >= 75, senão passa a promoção
    # Resumo semanal no Telegram (domingo, a partir das 18 h)
    "resumo_semanal": True,
    "dia_resumo_semanal": 6,              # 0 = segunda ... 6 = domingo
    "hora_resumo_semanal": 18,
    # Cópia de segurança diária da base de dados e das listas
    "copias_seguranca": True,
    "pasta_copias": "",                   # vazio: OneDrive\Caça-Preços (cópias) se existir, senão a pasta "copias"
    "copias_a_guardar": 14,
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "ntfy_topic": "",
}
CABECALHOS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36",
    "Accept-Language": "pt-PT,pt;q=0.9",
}


def carregar_config(caminho: Path) -> dict:
    cfg = dict(CONFIG_PADRAO)
    if caminho.exists():
        cfg.update(tomllib.loads(caminho.read_text(encoding="utf-8")))
    # Configurações antigas tinham 60 dias: o histórico passou a guardar-se pelo menos 1 ano
    cfg["dias_historico"] = max(int(cfg.get("dias_historico", 365)), 365)
    return cfg


def abrir_bd(cfg: dict) -> sqlite3.Connection:
    caminho = Path(cfg["base_dados"])
    if not caminho.is_absolute():
        caminho = DADOS / caminho
    db = sqlite3.connect(caminho, timeout=120)
    # WAL: a app pode ler enquanto uma procura escreve
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS produtos (
            url TEXT PRIMARY KEY, loja TEXT, nome TEXT, ean TEXT,
            ativo INTEGER DEFAULT 1, erros_seguidos INTEGER DEFAULT 0, criado TEXT);
        CREATE TABLE IF NOT EXISTS precos (
            url TEXT, quando TEXT, preco REAL, preco_referencia REAL);
        CREATE INDEX IF NOT EXISTS i_precos ON precos(url, quando);
        CREATE TABLE IF NOT EXISTS alertas (url TEXT, quando TEXT, preco REAL, motivo TEXT);
        CREATE INDEX IF NOT EXISTS i_alertas ON alertas(quando);
        CREATE TABLE IF NOT EXISTS saude (categoria TEXT, quando TEXT, produtos INTEGER, erro TEXT);
        CREATE TABLE IF NOT EXISTS avisos_saude (categoria TEXT, quando TEXT);
        CREATE TABLE IF NOT EXISTS sinais_de_vida (dia TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS estatisticas (
            dia TEXT, tipo TEXT, chave TEXT, mediana REAL, minimo REAL, maximo REAL, n INTEGER, lojas INTEGER,
            PRIMARY KEY (dia, tipo, chave));
        CREATE TABLE IF NOT EXISTS ignorados (url TEXT PRIMARY KEY, nome TEXT, quando TEXT);
        CREATE TABLE IF NOT EXISTS campanhas (loja TEXT, dia TEXT, fracao REAL, n INTEGER, PRIMARY KEY (loja, dia));
        CREATE TABLE IF NOT EXISTS tarefas_feitas (chave TEXT PRIMARY KEY, quando TEXT);
        """
    )
    colunas = {r[1] for r in db.execute("PRAGMA table_info(produtos)")}
    if "modelo" not in colunas:  # bases de dados criadas por versões anteriores
        db.execute("ALTER TABLE produtos ADD COLUMN modelo TEXT")
    col_alertas = {r[1] for r in db.execute("PRAGMA table_info(alertas)")}
    for col, tipo in (("nivel", "TEXT DEFAULT 'erro'"), ("pontuacao", "INTEGER"), ("razoes", "TEXT"), ("preco_normal", "REAL"),
                      ("confirmado", "TEXT"), ("nota_confirmacao", "TEXT"), ("minimo_30d", "REAL")):
        if col not in col_alertas:
            db.execute(f"ALTER TABLE alertas ADD COLUMN {col} {tipo}")
    db.execute("CREATE INDEX IF NOT EXISTS i_modelo ON produtos(modelo)")
    historia.criar(db)
    return db


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def loja_de(url: str) -> str | None:
    host = urlparse(url).netloc.lower()
    for nome in ("worten", "radiopopular", "fnac"):
        if nome in host:
            return nome
    return None


def adicionar(db: sqlite3.Connection, urls: list[str]) -> int:
    n = 0
    for u in urls:
        u = u.strip().split("?")[0].split("#")[0]
        if not u or urlparse(u).netloc.lower() not in LEITORES:
            print(f"[ignorado] {u}")
            continue
        cur = db.execute("INSERT OR IGNORE INTO produtos(url, loja, criado) VALUES (?,?,?)", (u, loja_de(u), agora()))
        n += cur.rowcount
    db.commit()
    return n


# ------------------------------------------------------------------ descoberta
def descobrir_worten(sessao, palavras: list[str], max_sitemaps: int, max_produtos: int) -> list[str]:
    indice = sessao.get("https://www.worten.pt/_/sitemap/sitemap_index_wortenpt.xml", timeout=30).text
    sitemaps = re.findall(r"<loc>([^<]+)</loc>", indice)[:max_sitemaps]
    palavras = [p.lower() for p in palavras]
    encontrados: list[str] = []
    for i, sm in enumerate(sitemaps, 1):
        print(f"  sitemap {i}/{len(sitemaps)} ...", file=sys.stderr)
        try:
            xml = sessao.get(sm, timeout=60).text
        except requests.RequestException as e:
            print(f"  falhou {sm}: {e}", file=sys.stderr)
            continue
        for u in re.findall(r"<loc>(https://www\.worten\.pt/produtos/[^<]+)</loc>", xml):
            slug = u.rsplit("/", 1)[-1]
            # slugs com "mrkean" são de vendedores externos (marketplace)
            if all(p in slug for p in palavras):
                encontrados.append(u)
                if len(encontrados) >= max_produtos:
                    return encontrados
        time.sleep(1)
    return encontrados


def descobrir_rp(sessao, paginas: list[str]) -> list[str]:
    paginas = paginas or ["https://www.radiopopular.pt/"]
    urls: set[str] = set()
    for pg in paginas:
        h = sessao.get(pg, timeout=30).text
        for slug in re.findall(r'href="(?:https://www\.radiopopular\.pt)?/produto/([a-z0-9-]+)"', h):
            urls.add(f"https://www.radiopopular.pt/produto/{slug}")
        time.sleep(1)
    return sorted(urls)


# ------------------------------------------------------------------ verificação
def verificar(db: sqlite3.Connection, cfg: dict, sessao, limite: int | None) -> None:
    linhas = db.execute("SELECT url FROM produtos WHERE ativo=1 ORDER BY loja, url").fetchall()
    urls = [r[0] for r in linhas][: limite or None]
    print(f"A verificar {len(urls)} produtos…")
    from desejos import calcular_alvos, carregar

    desejos = carregar(DADOS / "desejos.toml")
    calcular_alvos(db, desejos, cfg)
    alertas: list[Alerta] = []
    ultimo_pedido: dict[str, float] = {}
    ok = falhas = 0

    for url in urls:
        loja = loja_de(url)
        espera = cfg["pausa_segundos"] - (time.time() - ultimo_pedido.get(loja, 0))
        if espera > 0:
            time.sleep(espera + random.uniform(0, 1))
        ultimo_pedido[loja] = time.time()

        try:
            r = sessao.get(url, timeout=30)
            if r.status_code == 404:
                db.execute("UPDATE produtos SET ativo=0 WHERE url=?", (url,))
                continue
            r.raise_for_status()
            p = ler_produto(url, r.text)
        except (requests.RequestException, ErroLeitura, ValueError) as e:
            falhas += 1
            db.execute("UPDATE produtos SET erros_seguidos=erros_seguidos+1 WHERE url=?", (url,))
            db.execute("UPDATE produtos SET ativo=0 WHERE url=? AND erros_seguidos>=5", (url,))
            print(f"[erro] {url}: {e}")
            continue
        ok += 1
        novos = registar(db, p, cfg) + avisar_desejos(db, p, desejos, cfg)
        db.commit()
        enviar([a for a in novos if a.nivel == "erro"], cfg)  # erros: avisa logo
        alertas += novos
        db.commit()

    print(f"Lidos: {ok}  Falhas: {falhas}  Alertas: {sum(a.nivel == 'erro' for a in alertas)}")
    enviar_desejos(desejos_a_avisar(db, [a for a in alertas if a.nivel == "alvo"]), cfg)
    enviar_resumo([a for a in alertas if a.nivel == "promocao"], cfg)


def registar(
    db: sqlite3.Connection,
    p: Produto,
    cfg: dict,
    irmaos: list[float] | None = None,
    oficial: tuple[str, float] | None = None,
    modelo: str | None = None,
    stats: dict | None = None,
) -> list[Alerta]:
    """Guarda a leitura de preço, avalia-a e devolve os avisos novos (no máximo um).
    stats (opcional): contagem de descidas por loja, para detetar campanhas."""
    url = p.url
    mesmo_modelo: list[tuple[str, float]] = []
    if modelo:
        desde = (datetime.now(timezone.utc) - timedelta(hours=cfg["horas_validade_modelo"])).isoformat()
        # Último preço de cada produto com o mesmo modelo, noutras lojas; fica o mais barato por loja
        linhas = db.execute(
            """SELECT pr.loja, MIN(pc.preco) FROM produtos pr
               JOIN precos pc ON pc.url = pr.url
               WHERE pr.modelo=? AND pr.loja<>? AND pr.ativo=1 AND pc.quando >= ?
                 AND pc.quando = (SELECT MAX(quando) FROM precos WHERE url=pr.url)
               GROUP BY pr.loja""",
            (modelo, p.loja, desde),
        ).fetchall()
        mesmo_modelo = [(l, v) for l, v in linhas if v]
        if len(mesmo_modelo) < cfg["min_lojas_modelo"]:
            # Poucas lojas hoje: usa a mediana guardada dos últimos 30 dias para este modelo,
            # desde que tenha sido calculada com vários produtos/lojas
            dia30 = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
            r = db.execute(
                """SELECT AVG(mediana), COUNT(*) FROM estatisticas
                   WHERE tipo='modelo' AND chave=? AND dia>=? AND lojas>=2""", (modelo, dia30)
            ).fetchone()
            if r and r[0] and r[1] >= cfg.get("min_dias_mediana_modelo", 3):
                mesmo_modelo = [(f"mediana de {r[1]} dias", r[0])] * cfg["min_lojas_modelo"]
    historico = [x[0] for x in db.execute("SELECT preco FROM precos WHERE url=? ORDER BY quando", (url,))]
    outros = []
    if p.ean:
        outros = db.execute(
            """SELECT pr.loja, pc.preco FROM produtos pr
               JOIN precos pc ON pc.url = pr.url
               WHERE pr.ean=? AND pr.loja<>? AND pc.quando = (SELECT MAX(quando) FROM precos WHERE url=pr.url)""",
            (p.ean, p.loja),
        ).fetchall()

    db.execute("INSERT OR IGNORE INTO produtos(url, loja, criado) VALUES (?,?,?)", (url, p.loja, agora()))
    db.execute(
        "UPDATE produtos SET nome=?, ean=COALESCE(?, ean), modelo=?, erros_seguidos=0 WHERE url=?",
        (p.nome, p.ean, modelo, url),
    )
    # Só grava se o preço mudou ou se a última leitura igual tem mais de 24 h (poupa espaço)
    ultimo = db.execute("SELECT preco, quando FROM precos WHERE url=? ORDER BY quando DESC LIMIT 1", (url,)).fetchone()
    limite = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    if not ultimo or abs(ultimo[0] - p.preco) >= 0.01 or ultimo[1] < limite:
        db.execute("INSERT INTO precos VALUES (?,?,?,?)", (url, agora(), p.preco, p.preco_referencia))
    historia.guardar(db, url, p.preco)
    if stats is not None and historico:
        c = stats.setdefault(p.loja, [0, 0])
        c[0] += 1
        if p.preco <= historico[-1] * 0.85:
            c[1] += 1
    if db.execute("SELECT 1 FROM ignorados WHERE url=?", (url,)).fetchone():
        return []  # silenciado pelo utilizador (botão "Não me interessa"): guarda o preço, não avisa

    for a in avaliar(p, historico, outros, cfg, irmaos, oficial, mesmo_modelo):
        horas = cfg["horas_entre_alertas_repetidos"] if a.nivel == "erro" else cfg["horas_entre_promocoes_repetidas"]
        if not ja_avisado(db, url, p.preco, horas):
            historia.ajustar(a, historia.resumo_ano(db, url))
            if a.nivel == "promocao" and (a.pontuacao or 0) < cfg.get("pontuacao_minima_promocao", 35):
                continue
            cur = db.execute(
                "INSERT INTO alertas(url, quando, preco, motivo, nivel, pontuacao, razoes, preco_normal) VALUES (?,?,?,?,?,?,?,?)",
                (url, agora(), p.preco, a.motivo, a.nivel, a.pontuacao, json.dumps(a.razoes or [], ensure_ascii=False), a.preco_justo or a.preco_normal),
            )
            a.id = cur.lastrowid
            return [a]
    return []


def guardar_preco(db: sqlite3.Connection, p: Produto) -> None:
    """Guarda só o preço (sem avaliar nem avisar): esgotados, outros tamanhos, outro género."""
    db.execute("INSERT OR IGNORE INTO produtos(url, loja, criado) VALUES (?,?,?)", (p.url, p.loja, agora()))
    db.execute("UPDATE produtos SET nome=?, ean=COALESCE(?, ean) WHERE url=?", (p.nome, p.ean, p.url))
    ultimo = db.execute("SELECT preco, quando FROM precos WHERE url=? ORDER BY quando DESC LIMIT 1", (p.url,)).fetchone()
    limite = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    if not ultimo or abs(ultimo[0] - p.preco) >= 0.01 or ultimo[1] < limite:
        db.execute("INSERT INTO precos VALUES (?,?,?,?)", (p.url, agora(), p.preco, p.preco_referencia))
    historia.guardar(db, p.url, p.preco)


# Ronda rápida: nunca a Amazon nem as lojas em tentativa (mais pedidos = mais bloqueios) nem a roupa
_FORA_DA_RONDA = re.compile(r"^(amazon|tentativa|inform[aá]tica pt|moda)", re.I)


def varrer(db: sqlite3.Connection, cfg: dict, caminho_categorias: Path, so: list[str] | None,
           rapida: bool = False, loja: str | None = None, parcial: Path | None = None, caminho_config: str | None = None) -> None:
    """rapida: só as categorias quentes, poucas páginas. loja + parcial: processo filho que lê uma só loja."""
    from listagens import Navegador, listar
    from paralelo import loja_da_categoria

    categorias = tomllib.loads(caminho_categorias.read_text(encoding="utf-8")).get("categoria", [])
    if so:
        categorias = [c for c in categorias if any(s.lower() in c["nome"].lower() for s in so)]
    if rapida:
        quente = re.compile(cfg["categorias_quentes"], re.I)
        categorias = [{**c, "max_paginas": min(c.get("max_paginas", cfg["max_paginas"]), cfg["ronda_rapida_paginas"])}
                      for c in categorias if quente.search(c["nome"]) and not _FORA_DA_RONDA.search(c["nome"])]
    if loja:
        categorias = [c for c in categorias if loja_da_categoria(c) == loja]
    if not categorias:
        print("Nenhuma categoria para varrer.")
        return
    grupos: dict[str, int] = {}
    for c in categorias:
        grupos[loja_da_categoria(c)] = grupos.get(loja_da_categoria(c), 0) + 1
    em_paralelo = max(1, min(6, int(cfg.get("lojas_em_paralelo", 3))))
    if parcial is None and em_paralelo > 1 and len(grupos) > 1:
        from desejos import alvos_rapidos, carregar
        from paralelo import correr

        alvos_rapidos(db, carregar(DADOS / "desejos.toml"), cfg)  # uma vez, antes de arrancar as lojas
        print(f"  {len(categorias)} categorias de {len(grupos)} lojas, {em_paralelo} lojas ao mesmo tempo", flush=True)
        cmd = [sys.executable, "-u", str(PASTA / "monitor.py"), *(["--config", caminho_config] if caminho_config else []),
               "varrer", *(so or []), "--categorias", str(caminho_categorias), *(["--rapida"] if rapida else [])]
        r = correr(grupos, cmd, em_paralelo)
        terminar_procura(db, cfg, r["alertas"], r["lidos"], rapida)
        return

    alertas: list[Alerta] = []
    lidos = 0
    lojas_lidas: set[str] = set()
    excluir = re.compile(cfg["excluir_produtos"], re.I) if cfg.get("excluir_produtos") else None

    from apple import modelo_apple, precos_oficiais
    from modelos import chave_modelo

    from desejos import carregar

    desejos = carregar(DADOS / "desejos.toml")
    if desejos:
        from desejos import alvos_rapidos

        alvos_rapidos(db, desejos, cfg)
        auto = sum(1 for d in desejos if d.alvo_auto and not d.fixo)
        print(f"  Lista de desejos: {len(desejos)} produtos com preço-alvo ({auto} com alvo automático)", flush=True)
    oficiais = precos_oficiais()
    if oficiais:
        print(f"  Preços oficiais Apple: {len(oficiais)} modelos", flush=True)
    from campanhas import ajustar as ajustar_campanha, lojas_em_campanha, registar_descidas
    from confirmar import Confirmador, ajustar_pela_loja

    campanha = lojas_em_campanha(db, cfg)
    if campanha:
        print("  Em campanha (limites mais altos): " + ("todas as lojas (época de descontos)" if "*" in campanha else ", ".join(sorted(campanha))), flush=True)
    stats: dict[str, list[int]] = {}
    nav = Navegador(cfg.get("chromium_executavel") or None)
    conf = Confirmador(nav, cfg.get("max_confirmacoes_por_procura", 40)) if cfg.get("confirmar_na_pagina", True) else None

    def confirmar_alerta(a: Alerta) -> bool:
        """Abre a página do produto. Devolve False se o aviso deve ser descartado."""
        if conf is None:
            return True
        if a.confirmado is not None:  # já confirmado (ex.: "erro" que desceu a promoção)
            return a.confirmado != "diferente"
        c = conf.confirmar(a.produto.url, a.produto.preco, a.produto.loja)
        ajustar_pela_loja(a, c)
        if a.id:
            db.execute("UPDATE alertas SET confirmado=?, nota_confirmacao=?, minimo_30d=?, nivel=?, pontuacao=?, razoes=? WHERE rowid=?",
                       (c.estado, c.nota, c.minimo_30d, a.nivel, a.pontuacao, json.dumps(a.razoes or [], ensure_ascii=False), a.id))
            db.commit()  # não prender a base de dados enquanto abre a página seguinte
        print(f"    confirmação: {a.produto.nome[:50]} -> {c.estado} ({c.nota})", flush=True)
        if c.descartar:
            return False
        if c.estado == "esgotado" and a.nivel != "erro":
            return False
        return True

    try:
        for c in categorias:
            n = 0
            filtro = re.compile(c["filtro"], re.I) if c.get("filtro") else None
            cfg_cat = {**cfg, "preco_minimo_produto": c.get("preco_minimo", cfg["preco_minimo_produto"])}
            # Limites próprios da categoria (ex.: roupa só com descontos muito grandes)
            cfg_cat.update({k: v for k, v in c.items() if k in CONFIG_PADRAO and k != "preco_minimo_produto"})
            if c["nome"].lower().startswith("moda"):
                cfg_cat.update({k[len("moda_"):]: v for k, v in cfg.items() if k.startswith("moda_")})
            todos: list[Produto] = []
            guardados_sem_aviso = 0
            erro_cat = None
            usados = bool(re.search(r"outlet|segunda m[aã]o|recondicionad|reacondicionad|usad", c["nome"], re.I))
            try:
                for p in listar(nav, c["url"], c.get("max_paginas", cfg["max_paginas"]), cfg["pausa_segundos"]):
                    if filtro and not filtro.search(p.nome):
                        continue
                    if excluir and excluir.search(p.nome):
                        continue
                    todos.append(p)
                    lojas_lidas.add(p.loja)
            except Exception as e:  # uma categoria com problemas não pára as outras
                erro_cat = str(e).splitlines()[0][:200]
                print(f"[erro] {c['nome']}: {erro_cat}")

            # Versões do mesmo produto (cores, tamanhos, capacidades) para a regra dos "irmãos".
            # Inclui tamanhos que não lhe servem e sem stock: o preço deles também conta como referência.
            grupos: dict[str, list[Produto]] = {}
            for p in todos:
                grupos.setdefault(chave_grupo(p), []).append(p)

            for p in todos:
                # Esgotados, tamanhos que não servem e roupa do outro género: guarda o preço (histórico), não avisa
                if (not p.disponivel or (p.tamanho is not None and not tamanho_serve(p.tamanho, cfg["tamanhos"]))
                        or not genero_serve(p.genero, cfg.get("genero", "ambos"))):
                    guardar_preco(db, p)
                    guardados_sem_aviso += 1
                    continue
                irmaos = [o.preco for o in grupos[chave_grupo(p)] if o is not p and o.url != p.url]
                if usados:
                    # Outlet / segunda mão / recondicionados: nunca comparar com o preço de produtos novos
                    p.ean, oficial, chave = None, None, None
                    p.nota = (p.nota + " " if p.nota else "") + "Outlet/recondicionado: compare com o estado do artigo."
                else:
                    modelo = modelo_apple(p.nome, oficiais, cfg["apple_chip_minimo_mac"])
                    oficial = (modelo, oficiais[modelo]) if modelo else None
                    chave = chave_modelo(p.nome, oficiais, cfg["apple_chip_minimo_mac"])
                novos = registar(db, p, cfg_cat, irmaos, oficial, chave, stats)
                novos += [] if usados else avisar_desejos(db, p, desejos, cfg)
                novos = [a for a in novos if ajustar_campanha(a, campanha, cfg_cat)]
                erros = [a for a in novos if a.nivel in ("erro", "alvo")]
                if erros:
                    db.commit()
                    # possíveis erros: confirma na página e avisa logo, sem esperar pelo fim
                    erros = [a for a in erros if confirmar_alerta(a)]
                    # a confirmação pode ter mostrado que a loja já teve este preço: passa a promoção
                    enviar([a for a in erros if a.nivel == "erro"], cfg)
                    db.commit()
                    novos = [a for a in novos if a.nivel == "promocao"] + erros
                alertas += novos
                n += 1
            db.execute("INSERT INTO saude VALUES (?,?,?,?)", (c["nome"], agora(), len(todos), erro_cat))
            db.commit()
            lidos += n
            print(f"  {c['nome']}: {n} produtos", flush=True)
            if guardados_sem_aviso:
                print(f"    (+{guardados_sem_aviso} esgotados ou de outros tamanhos: preço guardado, sem aviso)", flush=True)
            if not todos and cfg.get("avisar_avarias"):
                verificar_avaria(db, c["nome"], erro_cat, cfg)

        # Campanha detetada nesta leitura: aplica já os limites mais altos às promoções
        if registar_descidas(db, cfg, stats):
            campanha = lojas_em_campanha(db, cfg)
        promocoes = [a for a in alertas if a.nivel == "promocao" and ajustar_campanha(a, campanha, cfg)]
        promocoes.sort(key=lambda a: (a.pontuacao or 0, a.desconto or 0), reverse=True)
        # As melhores promoções são confirmadas na página antes do resumo
        top = cfg.get("confirmar_promocoes_top", 12)
        if parcial:
            top = min(top, 4)  # por loja
        promocoes = [a for i, a in enumerate(promocoes) if i >= top or confirmar_alerta(a)]
        promocoes = [a for a in promocoes if (a.pontuacao or 0) >= cfg.get("pontuacao_minima_promocao", 35) or a.confirmado is None]
        db.commit()
    finally:
        if conf:
            conf.fechar()
        nav.fechar()
    finais = [a for a in alertas if a.nivel != "promocao"] + promocoes
    if parcial:
        from paralelo import para_dicionario

        parcial.write_text(json.dumps({"lidos": lidos, "alertas": [para_dicionario(a) for a in finais]}, ensure_ascii=False), encoding="utf-8")
        return
    terminar_procura(db, cfg, finais, lidos, rapida)


def terminar_procura(db: sqlite3.Connection, cfg: dict, alertas: list[Alerta], lidos: int, rapida: bool) -> None:
    """Depois de lidas as lojas todas: desejos agrupados, resumo de promoções, estatísticas e manutenção."""
    from paralelo import de_dicionario, para_dicionario

    promocoes = [a for a in alertas if a.nivel == "promocao"]
    alvos = [a for a in alertas if a.nivel == "alvo"]
    n_erros = sum(a.nivel == "erro" for a in alertas)
    print(f"Total lido: {lidos}  Possíveis erros: {n_erros}  Preços-alvo: {len(alvos)}  Promoções fortes: {len(promocoes)}")
    enviar_desejos(desejos_a_avisar(db, alvos), cfg)
    guardadas = DADOS / "promocoes_ronda.json"
    try:
        anteriores = [de_dicionario(x) for x in json.loads(guardadas.read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError, KeyError):
        anteriores = []
    vistos = {a.produto.url for a in promocoes}
    promocoes += [a for a in anteriores if a.produto.url not in vistos]
    if rapida:
        # Promoções da ronda rápida: seguem no resumo da próxima procura completa (um resumo por hora, não seis)
        guardadas.write_text(json.dumps([para_dicionario(a) for a in promocoes[:100]], ensure_ascii=False), encoding="utf-8")
        return
    guardadas.unlink(missing_ok=True)
    from desejos import alvos_rapidos, carregar

    desejos = carregar(DADOS / "desejos.toml")
    alvos_rapidos(db, desejos, cfg, forcar=True)
    guardar_estatisticas(db, desejos)
    limpar(db, cfg)
    enviar_resumo(promocoes, cfg)
    sinal_de_vida(db, cfg)
    from manutencao import copia_seguranca, resumo_semanal

    resumo_semanal(db, cfg)
    copia_seguranca(db, cfg)


def desejos_a_avisar(db: sqlite3.Connection, alvos: list[Alerta], dias: int = 3) -> list[tuple[str, Alerta, int]]:
    """Um aviso por desejo: o produto mais barato, e quantos outros há. O mesmo desejo só volta a
    avisar passados `dias` ou se aparecer pelo menos 3 % mais barato."""
    db.execute("CREATE TABLE IF NOT EXISTS desejos_avisados (nome TEXT PRIMARY KEY, preco REAL, quando TEXT)")
    grupos: dict[str, list[Alerta]] = {}
    for a in alvos:
        nome = a.motivo.removeprefix("preço-alvo atingido: ").split(" (alvo ")[0]
        grupos.setdefault(nome, []).append(a)
    desde = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
    out = []
    for nome, lista in grupos.items():
        melhor = min(lista, key=lambda a: a.produto.preco)
        r = db.execute("SELECT preco FROM desejos_avisados WHERE nome=? AND quando>=?", (nome, desde)).fetchone()
        if r and melhor.produto.preco > r[0] * 0.97:
            continue
        db.execute("INSERT OR REPLACE INTO desejos_avisados VALUES (?,?,?)", (nome, melhor.produto.preco, agora()))
        out.append((nome, melhor, len({a.produto.url for a in lista}) - 1))
    db.commit()
    return out


_CORES = (
    "preto|preta|branco|branca|azul|prateado|prata|cinzento|cinza|rosa|rosado|verde|vermelho|vermelha|dourado|"
    "dourada|laranja|roxo|lilas|lilás|amarelo|bege|castanho|camel|marinho|cru|caqui|bordeaux|bordô|grafite|"
    "titanio|titânio|natural|deserto|meia-noite|meia noite|luz das estrelas|sideral|cosmico|cósmico|indigo|índigo|"
    "citrico|cítrico|escuro|escura|claro|clara|black|white|blue|navy|grey|gray|silver|gold|green|red|pink|"
    "beige|brown|purple|ivory|silk|burgundy|ornamental|desert|midnight|starlight|space|cinzento sideral"
)
_RE_CORES = re.compile(rf"\b({_CORES})\b", re.I)


def chave_grupo(p: Produto) -> str:
    """Chave que junta versões do mesmo produto na mesma loja.

    Urban Project: o mesmo URL com variantes (#sku) -> todas as cores/tamanhos desse produto.
    Restantes: nome sem palavras de cor, por ex. 'iPhone 17 Pro Apple (6.3'' - 256 GB - Prateado)'
    e '... - Azul Escuro)' ficam no mesmo grupo. Capacidades diferentes (256 GB / 512 GB)
    ficam em grupos diferentes, porque o preço é legitimamente outro.
    """
    if "#" in p.url:
        return p.loja + "|" + p.url.split("#")[0]
    nome = _RE_CORES.sub(" ", p.nome.lower())
    nome = re.sub(r"[^\w.]+", " ", nome)
    return p.loja + "|" + " ".join(nome.split())


def sugerir_tamanhos(altura_cm: float, peso_kg: float) -> tuple[str, list[str]]:
    """Sugestão aproximada (tabelas europeias habituais de homem/unissexo):
    tamanho de cima pelo peso, ajustado à altura; cintura das calças em polegadas."""
    cima = "S" if peso_kg <= 62 else "M" if peso_kg <= 78 else "L" if peso_kg <= 90 else "XL" if peso_kg <= 102 else "XXL"
    if altura_cm >= 186 and cima in ("S", "M"):
        cima = {"S": "M", "M": "L"}[cima]
    cintura = 28 if peso_kg <= 60 else 29 if peso_kg <= 66 else 30 if peso_kg <= 72 else 31 if peso_kg <= 78 else 32 if peso_kg <= 84 else 33 if peso_kg <= 90 else 34 if peso_kg <= 96 else 36
    return cima, [str(cintura), str(cintura + 1)]


def configurar(caminho: Path) -> None:
    """Perguntas iniciais: género, altura/peso (sugere tamanhos), tamanhos. Grava em config.toml."""
    print("=== Configuração da roupa ===\n")
    op = input("Avisos de roupa de: 1) Homem  2) Mulher  3) Ambos  [3]: ").strip() or "3"
    genero = {"1": "homem", "2": "mulher"}.get(op, "ambos")
    cima, cintura = "M", ["31", "32"]
    try:
        altura = float(input("Altura em metros (ex.: 1.77) [Enter para saltar]: ").replace(",", ".") or 0)
        peso = float(input("Peso em kg (ex.: 75) [Enter para saltar]: ").replace(",", ".") or 0)
        if altura and peso:
            cima, cintura = sugerir_tamanhos(altura * 100 if altura < 3 else altura, peso)
            print(f"\nSugestão: parte de cima {cima}; calças cintura {cintura[0]} ou {cintura[1]}.")
    except ValueError:
        print("Valor inválido; vou usar M e cintura 31/32.")
    t_cima = input(f"Tamanhos parte de cima, separados por espaço [{cima}]: ").split() or [cima]
    t_calcas = input(f"Cintura das calças [{' '.join(cintura)}]: ").split() or cintura
    t_pes = input("Sapatilhas/ténis (ex.: 40 41) [Enter para não filtrar]: ").split()
    tamanhos = [t.upper() for t in t_cima] + t_calcas + t_pes

    texto = caminho.read_text(encoding="utf-8") if caminho.exists() else ""
    valores = [("genero", f'"{genero}"'), ("tamanhos", "[" + ", ".join(f'"{t}"' for t in tamanhos) + "]")]
    for chave, valor in valores:
        linha = f"{chave} = {valor}"
        if re.search(rf"^\s*{chave}\s*=", texto, re.M):
            texto = re.sub(rf"^\s*{chave}\s*=.*$", linha, texto, count=1, flags=re.M)
        else:
            texto = linha + "\n" + texto
    caminho.write_text(texto, encoding="utf-8")
    print(f"\nGravado em {caminho.name}: genero = {genero}; tamanhos = {tamanhos}")
    if not t_pes:
        print("(Sapatilhas sem filtro de tamanho: avisa de todos os números.)")


def genero_serve(genero: str | None, escolhido: str) -> bool:
    """Peças sem género conhecido (unissexo, eletrónica) passam sempre."""
    escolhido = (escolhido or "ambos").strip().lower()
    return escolhido not in ("homem", "mulher") or genero is None or genero == escolhido


def tamanho_serve(tamanho: str, aceites: list[str]) -> bool:
    """'M' -> M; 'W30/L32' ou '30/32' -> 30 (cintura); '40 2/3' -> 40. Lista vazia aceita tudo."""
    if not aceites:
        return True
    t = tamanho.strip().upper()
    if t in ("", "TU", "ÚNICO", "UNICO", "TAMANHO ÚNICO", "ONE SIZE", "OS"):
        return True
    primeiro = re.split(r"[\s/]+", t)[0].lstrip("W")
    return primeiro in {a.strip().upper() for a in aceites}


def sinal_de_vida(db: sqlite3.Connection, cfg: dict) -> None:
    """Uma vez por dia (a partir de hora_sinal_de_vida) envia o resumo das últimas 24 h."""
    if not cfg.get("sinal_de_vida_diario"):
        return
    local = datetime.now().astimezone()
    if local.hour < cfg["hora_sinal_de_vida"]:
        return
    dia = local.date().isoformat()
    if db.execute("SELECT 1 FROM sinais_de_vida WHERE dia=?", (dia,)).fetchone():
        return
    desde = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    leituras, produtos = db.execute("SELECT COUNT(*), COALESCE(SUM(produtos),0) FROM saude WHERE quando>=?", (desde,)).fetchone()
    ultimas = db.execute(
        """SELECT categoria, produtos FROM saude s WHERE quando = (SELECT MAX(quando) FROM saude WHERE categoria=s.categoria)"""
    ).fetchall()
    from notificar import enviar_sinal_de_vida

    enviar_sinal_de_vida(
        {
            "leituras": leituras,
            "produtos": produtos,
            "erros": db.execute("SELECT COUNT(*) FROM alertas WHERE quando>=? AND nivel='erro'", (desde,)).fetchone()[0],
            "promocoes": db.execute("SELECT COUNT(*) FROM alertas WHERE quando>=? AND nivel='promocao'", (desde,)).fetchone()[0],
            "sem_produtos": [c for c, n in ultimas if not n and not c.startswith("Tentativa - ")],
        },
        cfg,
    )
    db.execute("INSERT INTO sinais_de_vida VALUES (?)", (dia,))
    db.commit()


def guardar_estatisticas(db: sqlite3.Connection, desejos: list | None = None) -> None:
    """Guarda, por dia, a mediana/mínimo/máximo de cada modelo (todas as lojas) e de cada desejo.
    Fica um ano de histórico (tabela 'estatisticas'), usado na deteção e no relatório."""
    from statistics import median

    dia = datetime.now(timezone.utc).date().isoformat()
    desde = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    linhas = db.execute(
        """SELECT pr.modelo, pr.loja, pc.preco FROM produtos pr JOIN precos pc ON pc.url = pr.url
           WHERE pr.modelo IS NOT NULL AND pr.ativo=1 AND pc.quando >= ?
             AND pc.quando = (SELECT MAX(quando) FROM precos WHERE url = pr.url)""", (desde,)
    ).fetchall()
    grupos: dict[str, list] = {}
    for modelo, loja, preco in linhas:
        grupos.setdefault(modelo, []).append((loja, preco))
    for modelo, v in grupos.items():
        ps = [p for _, p in v]
        db.execute("INSERT OR REPLACE INTO estatisticas VALUES (?,?,?,?,?,?,?,?)",
                   (dia, "modelo", modelo, median(ps), min(ps), max(ps), len(ps), len({l for l, _ in v})))
    for d in desejos or []:
        if d.mediana:
            db.execute("INSERT OR REPLACE INTO estatisticas VALUES (?,?,?,?,?,?,?,?)",
                       (dia, "desejo", d.nome, d.mediana, d.minimo_30d, None, None, None))
    db.commit()


def limpar(db: sqlite3.Connection, cfg: dict) -> None:
    """Apaga leituras antigas para a base de dados não crescer sem fim (as estatísticas diárias ficam 1 ano)."""
    desde = (datetime.now(timezone.utc) - timedelta(days=cfg["dias_historico"])).isoformat()
    for tabela in ("precos", "alertas", "saude"):
        db.execute(f"DELETE FROM {tabela} WHERE quando < ?", (desde,))
    ano = (datetime.now(timezone.utc) - timedelta(days=365)).date().isoformat()
    db.execute("DELETE FROM estatisticas WHERE dia < ?", (ano,))
    historia.limpar(db)
    db.commit()


def verificar_avaria(db: sqlite3.Connection, categoria: str, erro: str | None, cfg: dict) -> None:
    """Avisa se uma categoria que costumava ter produtos deu 0 nas duas últimas leituras."""
    ultimas = [r[0] for r in db.execute(
        "SELECT produtos FROM saude WHERE categoria=? ORDER BY quando DESC LIMIT 2", (categoria,))]
    ja_funcionou = db.execute(
        "SELECT 1 FROM saude WHERE categoria=? AND produtos>0 LIMIT 1", (categoria,)).fetchone()
    if len(ultimas) < 2 or any(ultimas) or not ja_funcionou:
        return
    desde = (datetime.now(timezone.utc) - timedelta(hours=cfg["horas_entre_avisos_avaria"])).isoformat()
    if db.execute("SELECT 1 FROM avisos_saude WHERE categoria=? AND quando>=?", (categoria, desde)).fetchone():
        return
    db.execute("INSERT INTO avisos_saude VALUES (?,?)", (categoria, agora()))
    db.commit()
    enviar_avaria(categoria, erro, cfg)


def avisar_desejos(db: sqlite3.Connection, p: Produto, desejos: list, cfg: dict) -> list[Alerta]:
    """Lista de desejos: aviso imediato quando um produto chega ao preço-alvo."""
    if not desejos or not p.disponivel:
        return []
    if db.execute("SELECT 1 FROM ignorados WHERE url=?", (p.url,)).fetchone():
        return []
    from desejos import verificar_desejos

    novos = []
    for a in verificar_desejos(p, desejos):
        if not ja_avisado(db, p.url, p.preco, cfg["horas_entre_alertas_repetidos"], nivel="alvo"):
            cur = db.execute(
                "INSERT INTO alertas(url, quando, preco, motivo, nivel, preco_normal) VALUES (?,?,?,?,?,?)",
                (p.url, agora(), p.preco, a.motivo, a.nivel, a.preco_normal),
            )
            a.id = cur.lastrowid
            novos.append(a)
    return novos


def ja_avisado(db, url: str, preco: float, horas: float, nivel: str | None = None) -> bool:
    desde = (datetime.now(timezone.utc) - timedelta(hours=horas)).isoformat()
    sql = "SELECT 1 FROM alertas WHERE url=? AND quando>=? AND ABS(preco-?)<0.01"
    args: tuple = (url, desde, preco)
    if nivel:
        sql += " AND nivel=?"
        args += (nivel,)
    return db.execute(sql, args).fetchone() is not None


def listar(db) -> None:
    q = """SELECT p.loja, p.nome, pc.preco, p.url FROM produtos p
           LEFT JOIN precos pc ON pc.url=p.url AND pc.quando=(SELECT MAX(quando) FROM precos WHERE url=p.url)
           WHERE p.ativo=1 ORDER BY p.loja, p.nome"""
    for loja, nome, preco, url in db.execute(q):
        print(f"{loja:13} {preco if preco is not None else '—':>9}  {(nome or url)[:80]}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(DADOS / "config.toml"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("adicionar"); a.add_argument("urls", nargs="*"); a.add_argument("--ficheiro")
    w = sub.add_parser("descobrir-worten"); w.add_argument("palavras", nargs="+")
    w.add_argument("--max-sitemaps", type=int, default=20); w.add_argument("--max", type=int, default=300)
    rp = sub.add_parser("descobrir-rp"); rp.add_argument("paginas", nargs="*")
    v = sub.add_parser("verificar"); v.add_argument("--limite", type=int)
    vr = sub.add_parser("varrer"); vr.add_argument("so", nargs="*", help="só categorias cujo nome contenha isto")
    vr.add_argument("--categorias", default=str(PASTA / "categorias.toml"))
    vr.add_argument("--rapida", action="store_true", help="só as categorias quentes, poucas páginas")
    vr.add_argument("--loja", help=argparse.SUPPRESS); vr.add_argument("--parcial", help=argparse.SUPPRESS)
    sub.add_parser("listar"); sub.add_parser("testar-aviso"); sub.add_parser("configurar")
    rel = sub.add_parser("relatorio"); rel.add_argument("--nao-abrir", action="store_true")
    args = ap.parse_args()
    preparar()

    if args.cmd == "configurar":
        configurar(Path(args.config))
        return
    cfg = carregar_config(Path(args.config))
    db = abrir_bd(cfg)
    sessao = requests.Session()
    sessao.headers.update(CABECALHOS)

    if args.cmd == "adicionar":
        urls = list(args.urls)
        if args.ficheiro:
            urls += [l for l in Path(args.ficheiro).read_text().splitlines() if l.strip() and not l.startswith("#")]
        print(f"Adicionados {adicionar(db, urls)} produtos.")
    elif args.cmd == "descobrir-worten":
        urls = descobrir_worten(sessao, args.palavras, args.max_sitemaps, args.max)
        print(f"Encontrados {len(urls)}; novos: {adicionar(db, urls)}")
    elif args.cmd == "descobrir-rp":
        urls = descobrir_rp(sessao, args.paginas)
        print(f"Encontrados {len(urls)}; novos: {adicionar(db, urls)}")
    elif args.cmd == "verificar":
        verificar(db, cfg, sessao, args.limite)
    elif args.cmd == "varrer":
        varrer(db, cfg, Path(args.categorias), args.so, args.rapida, args.loja,
               Path(args.parcial) if args.parcial else None, args.config)
    elif args.cmd == "relatorio":
        from relatorio import gerar

        gerar(db, DADOS / "relatorio.html", abrir=not args.nao_abrir)
    elif args.cmd == "listar":
        listar(db)
    elif args.cmd == "testar-aviso":
        from notificar import _enviar_texto, estado_envio, formatar

        print(estado_envio(cfg))
        teste = Alerta(Produto("worten", "https://www.worten.pt", "Produto de teste", 49.99), "teste", 499.99)
        print(formatar(teste), "\n")
        if _enviar_texto(formatar(teste), cfg, "Teste"):
            print(">>> Mensagem de teste ENTREGUE. Veja a conversa com o seu bot no Telegram.")
        else:
            print(">>> A mensagem de teste NÃO foi entregue. Veja a linha [aviso] acima ou a configuração.")


if __name__ == "__main__":
    main()
