#!/usr/bin/env python3
"""
Caça-Preços: a app do monitor de preços, para o computador.

- Abre uma janela própria (Edge/Chrome em modo app; se não houver, o browser normal).
- Corre em segundo plano: procura preços sozinha de hora a hora (roupa de 3 em 3 horas),
  avisa pelo Telegram e guarda tudo na base de dados local (precos.db).
- Tudo fica no computador: não há GitHub nem cloud.

Uso:
  pythonw app.py            abre a janela (e arranca o motor, se ainda não estiver a correr)
  pythonw app.py --fundo    só o motor, sem janela (é assim que arranca com o Windows)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import tomllib
import traceback
import webbrowser
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from urllib.parse import parse_qs, urlparse
from urllib.request import urlopen

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA))
os.chdir(PASTA)
from dados import DADOS, VERSAO, preparar  # noqa: E402
preparar()

# Sem consola (pythonw) o print não tem para onde ir: vai para app.log
if sys.stdout is None or not sys.stdout.isatty():
    try:
        _log = open(DADOS / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = _log
    except OSError:
        pass

import monitor  # noqa: E402
from desejos import calcular_alvos, carregar as carregar_desejos  # noqa: E402

CONFIG = DADOS / "config.toml"
DESEJOS = DADOS / "desejos.toml"
CATEGORIAS = PASTA / "categorias.toml"
REGISTO = DADOS / "monitor.log"
UI = PASTA / "app_ui.html"

# Lojas como aparecem na app; cada uma corresponde a categorias de categorias.toml pelo início do nome
LOJAS_APP = [
    ("worten", "Worten", "eletronica", "Worten - "),
    ("radiopopular", "Radio Popular", "eletronica", "Radio Popular - "),
    ("globaldata", "Globaldata", "eletronica", "Globaldata - "),
    ("castro", "Castro Electrónica", "eletronica", "Castro - "),
    ("auchan", "Auchan", "eletronica", "Auchan - "),
    ("tek4life", "Tek4life", "eletronica", "Tek4life - "),
    ("darty", "Darty (antiga MediaMarkt)", "eletronica", "Darty - "),
    ("ldlc", "LDLC Espanha", "eletronica", "LDLC ES - "),
    ("amazon_tech", "Amazon Espanha · tecnologia", "eletronica", "Amazon ES Tech - "),
    ("coolmod", "Coolmod (Espanha)", "eletronica", "Coolmod - "),
    ("mediamarkt_es", "MediaMarkt Espanha", "eletronica", "MediaMarkt ES - "),
    ("infopt", "Inforpor, PCMontagens, Alientech, Redcomputer, König", "eletronica", "Informática PT - "),
    ("marcas", "Lojas oficiais: Logitech G e Samsung", "eletronica", "Marcas - "),
    ("tentativa", "PCDiga · PCComponentes · Chip7 · Novo Atalho (tentativa)", "eletronica", "Tentativa - "),
    ("urbanproject", "Urban Project", "moda", "Moda - Urban Project"),
    ("tommy", "Tommy Hilfiger (loja oficial)", "moda", "Moda - Tommy"),
    ("amazon_moda", "Amazon Espanha · roupa", "moda", "Moda - Amazon"),
    ("sportzone", "Sport Zone · sapatilhas", "moda", "Moda - Sport Zone"),
]
NOMES_LOJA_BD = {
    "worten": "Worten", "radiopopular": "Radio Popular", "globaldata": "Globaldata", "castro": "Castro",
    "auchan": "Auchan", "tek4life": "Tek4life", "darty": "Darty", "ldlc": "LDLC Espanha", "amazon": "Amazon Espanha",
    "urbanproject": "Urban Project", "tommy": "Tommy Hilfiger", "pcdiga": "PCDiga", "pccomponentes": "PCComponentes",
    "chip7": "Chip7", "novoatalho": "Novo Atalho", "fnac": "Fnac", "logitech": "Logitech G", "samsung": "Samsung",
    "coolmod": "Coolmod", "mediamarkt": "MediaMarkt ES", "sprintersports": "Sport Zone",
    "inforpor": "Inforpor", "pcmontagens": "PCMontagens", "alientech": "Alientech", "redcomputer": "Redcomputer", "konig": "König",
}

PADROES_APP = {
    "app_porta": 8765,
    "procura_automatica": True,
    "intervalo_eletronica_min": 60,
    "intervalo_moda_min": 180,
    "intervalo_rapida_min": 10,       # ronda às promoções, outlets e categorias caras; 0 = desligada
    "intervalo_comunidades_min": 10,
    "lojas_desligadas": [],
}


# ------------------------------------------------------------------------ configuração
def cfg() -> dict:
    c = monitor.carregar_config(CONFIG)
    for k, v in PADROES_APP.items():
        c.setdefault(k, v)
    return c


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def gravar_config(valores: dict) -> None:
    """Muda só as linhas destas chaves em config.toml (o resto, e os comentários, ficam)."""
    texto = CONFIG.read_text(encoding="utf-8") if CONFIG.exists() else ""
    for chave, valor in valores.items():
        linha = f"{chave} = {_toml(valor)}"
        if re.search(rf"^\s*{re.escape(chave)}\s*=", texto, re.M):
            texto = re.sub(rf"^\s*{re.escape(chave)}\s*=.*$", lambda _m: linha, texto, count=1, flags=re.M)
        else:
            texto = linha + "\n" + texto
    tomllib.loads(texto)  # nunca gravar um ficheiro inválido
    CONFIG.write_text(texto, encoding="utf-8")


def bd() -> sqlite3.Connection:
    db = monitor.abrir_bd(cfg())
    db.row_factory = sqlite3.Row
    return db


def categorias() -> list[dict]:
    return tomllib.loads(CATEGORIAS.read_text(encoding="utf-8")).get("categoria", [])


# ------------------------------------------------------------------------ motor
NOMES_PROCURA = {"eletronica": "procura de eletrónica", "moda": "procura de roupa", "rapida": "ronda rápida"}


class Motor:
    """Faz as procuras (uma de cada vez) num processo à parte e agenda as seguintes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.atual: dict | None = None        # {tipo, inicio, total, feitas, categoria}
        self.linhas: deque[str] = deque(maxlen=400)
        self.ultima: dict[str, float] = {}    # tipo -> epoch do fim da última procura
        self.fila: list[str] = []
        self.parar = threading.Event()
        self.acordar = threading.Event()  # um pedido novo não espera pela próxima volta
        estado = DADOS / ".estado_app.json"
        try:
            self.ultima = json.loads(estado.read_text())
        except (OSError, ValueError):
            pass

    def _gravar_estado(self):
        try:
            (DADOS / ".estado_app.json").write_text(json.dumps(self.ultima))
        except OSError:
            pass

    def filtros(self, tipo: str) -> list[str]:
        desligadas = set(cfg().get("lojas_desligadas", []))
        return [pref for chave, _, t, pref in LOJAS_APP if (t == ("eletronica" if tipo == "rapida" else tipo) or tipo == "tudo") and chave not in desligadas]

    def pedir(self, tipo: str) -> bool:
        with self.lock:
            if tipo in self.fila or (self.atual and self.atual["tipo"] == tipo):
                return False
            self.fila.append(tipo)
        self.acordar.set()
        return True

    def cancelar(self):
        with self.lock:
            self.fila.clear()
            if self.proc and self.proc.poll() is None:
                if os.name == "nt":  # fecha também o Chromium que a procura abriu
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)], creationflags=0x08000000,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    self.proc.terminate()

    def proxima(self, tipo: str) -> float | None:
        c = cfg()
        if not c.get("procura_automatica", True):
            return None
        mins = c[f"intervalo_{tipo}_min"]
        if not mins:
            return None
        return self.ultima.get(tipo, 0) + mins * 60

    def ciclo(self):
        # 1.ª procura de eletrónica pouco depois de abrir, se a última foi há muito tempo
        while not self.parar.is_set():
            try:
                agora = time.time()
                for tipo in ("eletronica", "moda", "rapida"):  # a completa passa à frente da rápida
                    prox = self.proxima(tipo)
                    if prox is not None and agora >= prox and self.filtros(tipo):
                        self.pedir(tipo)
                tipo = None
                with self.lock:
                    if self.fila and not self.atual:
                        tipo = self.fila.pop(0)
                if tipo:
                    self.correr(tipo)
                elif time.time() - getattr(self, "_manut", 0) > 3600:
                    # Cópia diária e resumo de domingo também quando não há procuras (ex.: procura automática desligada)
                    self._manut = time.time()
                    import manutencao
                    db = monitor.abrir_bd(cfg())
                    try:
                        manutencao.copia_seguranca(db, cfg())
                        manutencao.resumo_semanal(db, cfg())
                    finally:
                        db.close()
                    ver_atualizacao()  # no máximo de 6 em 6 horas
            except Exception:
                traceback.print_exc()
            self.acordar.wait(15)
            self.acordar.clear()

    def correr(self, tipo: str):
        filtros = self.filtros(tipo)
        if not filtros:
            return
        rapida = tipo == "rapida"
        quente = re.compile(cfg()["categorias_quentes"], re.I)
        total = sum(1 for c in categorias() if any(f.lower() in c["nome"].lower() for f in filtros)
                    and (not rapida or (quente.search(c["nome"]) and not monitor._FORA_DA_RONDA.search(c["nome"]))))
        exe = sys.executable
        if exe.lower().endswith("pythonw.exe"):
            exe = exe[:-len("pythonw.exe")] + "python.exe"
        cmd = [exe, "-u", str(PASTA / "monitor.py"), "varrer", *filtros, *(["--rapida"] if rapida else [])]
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: sem janela preta
        with self.lock:
            self.atual = {"tipo": tipo, "inicio": time.time(), "total": total, "feitas": 0, "categoria": "a arrancar…"}
        cab = f"\n===== {datetime.now():%d/%m %H:%M} · {NOMES_PROCURA[tipo]} ====="
        self._linha(cab)
        try:
            self.proc = subprocess.Popen(cmd, cwd=PASTA, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", creationflags=flags)
            for linha in self.proc.stdout:
                linha = linha.rstrip()
                self._linha(linha)
                m = re.match(r"^  (.+): (\d+) produtos$", linha)
                if m:
                    with self.lock:
                        self.atual["feitas"] += 1
                        self.atual["categoria"] = m.group(1)
                elif linha.startswith("[erro]"):
                    with self.lock:
                        self.atual["feitas"] += 1
            self.proc.wait()
        except Exception as e:
            self._linha(f"[erro] não consegui correr a procura: {e}")
        finally:
            with self.lock:
                self.atual = None
                self.proc = None
            self.ultima[tipo] = time.time()
            if tipo == "eletronica":
                self.ultima["rapida"] = time.time()  # acabou de ler tudo: a ronda rápida espera
            self._gravar_estado()
            Cache.limpar()

    def _linha(self, linha: str):
        self.linhas.append(linha)
        try:
            with open(REGISTO, "a", encoding="utf-8") as f:
                f.write(linha + "\n")
        except OSError:
            pass

    def estado(self) -> dict:
        with self.lock:
            atual = dict(self.atual) if self.atual else None
            fila = list(self.fila)
        return {
            "a_procurar": atual,
            "fila": fila,
            "ultima": {t: self.ultima.get(t) for t in ("eletronica", "moda", "rapida")},
            "proxima": {t: self.proxima(t) for t in ("eletronica", "moda", "rapida")},
            "comunidades": COMUNIDADES,
        }


MOTOR = Motor()


COMUNIDADES: dict = {"quando": None, "lidas": 0, "avisos": 0, "falhas": []}


def ciclo_comunidades():
    """Lê os feeds das comunidades à parte das procuras (são segundos, não precisam do navegador)."""
    while not MOTOR.parar.is_set():
        c = cfg()
        if c.get("comunidades", True):
            try:
                import comunidades
                db = monitor.abrir_bd(c)
                try:
                    r = comunidades.verificar(db, c)
                finally:
                    db.close()
                COMUNIDADES.update(quando=time.time(), lidas=r["lidas"], avisos=COMUNIDADES["avisos"] + r["avisos"], falhas=r["falhas"])
                if r["avisos"] or r["falhas"]:
                    MOTOR._linha(f"  Comunidades: {r['novas']} publicações novas, {r['avisos']} avisos" + ("; falhou " + "; ".join(r["falhas"]) if r["falhas"] else ""))
            except Exception:
                traceback.print_exc()
        MOTOR.parar.wait(max(5, int(c.get("intervalo_comunidades_min", 10))) * 60)


class Cache:
    """Cálculos pesados (análise, lista de desejos) guardados até à próxima procura."""
    _d: dict = {}
    _lock = threading.Lock()

    @classmethod
    def obter(cls, chave, funcao, validade=1800):
        with cls._lock:
            v = cls._d.get(chave)
            if v and time.time() - v[0] < validade:
                return v[1]
        r = funcao()
        with cls._lock:
            cls._d[chave] = (time.time(), r)
        return r

    @classmethod
    def limpar(cls):
        with cls._lock:
            cls._d.clear()


# ------------------------------------------------------------------------ dados para a janela
def _iso(dias=0, horas=0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=dias, hours=horas)).isoformat()


def resumo() -> dict:
    db = bd()
    try:
        d1 = _iso(dias=1)
        n_prod = db.execute("SELECT COUNT(*) FROM produtos WHERE ativo=1").fetchone()[0]
        lidos = db.execute("SELECT COUNT(DISTINCT url) FROM precos WHERE quando>=?", (d1,)).fetchone()[0]
        por_nivel = dict(db.execute("SELECT nivel, COUNT(*) FROM alertas WHERE quando>=? GROUP BY nivel", (_iso(dias=7),)).fetchall())
        ultima_saude = db.execute("SELECT MAX(quando) FROM saude").fetchone()[0]
        from campanhas import lojas_em_campanha
        from manutencao import ultima_copia
        c = cfg()
        camp = lojas_em_campanha(db, c)
        n_ign = db.execute("SELECT COUNT(*) FROM ignorados").fetchone()[0]
        return {"produtos": n_prod, "lidos_24h": lidos, "avisos_7d": por_nivel, "ultima_leitura": ultima_saude,
                "campanha": ["todas as lojas (época de descontos)"] if "*" in camp else sorted(NOMES_LOJA_BD.get(l, l) for l in camp),
                "ignorados": n_ign, "copia": ultima_copia(c),
                "bot": {"ativo": BOT.ativo if BOT else False, "erro": BOT.erro if BOT else None}}
    finally:
        db.close()


def ofertas(dias: int = 14) -> list[dict]:
    db = bd()
    try:
        linhas = db.execute(
            """SELECT a.url, a.quando, a.preco, a.motivo, a.nivel, a.pontuacao, a.razoes, a.preco_normal,
                      a.confirmado, a.nota_confirmacao, a.minimo_30d, p.loja, p.nome,
                      (SELECT preco FROM precos WHERE url=a.url ORDER BY quando DESC LIMIT 1) AS agora,
                      (SELECT quando FROM precos WHERE url=a.url ORDER BY quando DESC LIMIT 1) AS lido
               FROM alertas a JOIN produtos p ON p.url = a.url
               WHERE a.quando >= ? AND a.url NOT IN (SELECT url FROM ignorados)
               ORDER BY a.quando DESC LIMIT 600""",
            (_iso(dias=dias),),
        ).fetchall()
        vistos, out = set(), []
        for r in linhas:
            if r["url"] in vistos:  # só o aviso mais recente de cada produto
                continue
            vistos.add(r["url"])
            if r["confirmado"] == "diferente":  # a página do produto desmentiu a listagem
                continue
            try:
                razoes = json.loads(r["razoes"]) if r["razoes"] else []
            except ValueError:
                razoes = []
            out.append({
                "url": r["url"], "quando": r["quando"], "preco": r["preco"], "motivo": r["motivo"], "nivel": r["nivel"],
                "nota": r["pontuacao"], "razoes": razoes, "normal": r["preco_normal"],
                "loja": NOMES_LOJA_BD.get(r["loja"], r["loja"]), "nome": r["nome"] or r["url"],
                "agora": r["agora"], "lido": r["lido"],
                "confirmado": r["confirmado"], "nota_confirmacao": r["nota_confirmacao"], "minimo_30d": r["minimo_30d"],
            })
        return out
    finally:
        db.close()


def produto(url: str) -> dict:
    db = bd()
    try:
        p = db.execute("SELECT loja, nome, modelo FROM produtos WHERE url=?", (url,)).fetchone()
        if not p:
            return {}
        hist = [dict(quando=q, preco=v, ref=r) for q, v, r in
                db.execute("SELECT quando, preco, preco_referencia FROM precos WHERE url=? ORDER BY quando", (url,))]
        outras = []
        if p["modelo"]:
            outras = [dict(loja=NOMES_LOJA_BD.get(l, l), nome=n, url=u, preco=v) for l, n, u, v in db.execute(
                """SELECT pr.loja, pr.nome, pr.url,
                          (SELECT preco FROM precos WHERE url=pr.url ORDER BY quando DESC LIMIT 1)
                   FROM produtos pr WHERE pr.modelo=? AND pr.url<>? AND pr.ativo=1""", (p["modelo"], url)) if v]
            outras.sort(key=lambda x: x["preco"])
        # Antes das leituras completas (60 dias), o resumo diário de 12 meses
        primeiro = hist[0]["quando"][:10] if hist else "9999"
        antigos = [dict(quando=d + "T12:00:00+00:00", preco=m, ref=None) for d, m in db.execute(
            "SELECT dia, minimo FROM precos_dia WHERE url=? AND dia<? ORDER BY dia", (url, primeiro))]
        hist = antigos + hist
        precos = [h["preco"] for h in hist]
        return {
            "url": url, "loja": NOMES_LOJA_BD.get(p["loja"], p["loja"]), "nome": p["nome"], "historico": hist,
            "minimo": min(precos) if precos else None, "maximo": max(precos) if precos else None,
            "mediana": median(precos) if precos else None, "outras_lojas": outras[:12],
            "ignorado": db.execute("SELECT 1 FROM ignorados WHERE url=?", (url,)).fetchone() is not None,
        }
    finally:
        db.close()


def pesquisa(q: str) -> list[dict]:
    palavras = [w for w in re.split(r"\s+", q.strip()) if w][:6]
    if not palavras:
        return []
    db = bd()
    try:
        sql = """SELECT p.url, p.loja, p.nome,
                        (SELECT preco FROM precos WHERE url=p.url ORDER BY quando DESC LIMIT 1) AS agora,
                        (SELECT quando FROM precos WHERE url=p.url ORDER BY quando DESC LIMIT 1) AS lido,
                        (SELECT MIN(preco) FROM precos WHERE url=p.url AND quando>=?) AS minimo
                 FROM produtos p WHERE p.ativo=1 AND """ + " AND ".join("p.nome LIKE ?" for _ in palavras)
        linhas = db.execute(sql + " LIMIT 400", (_iso(dias=30), *[f"%{w}%" for w in palavras])).fetchall()
        out = [dict(url=r["url"], loja=NOMES_LOJA_BD.get(r["loja"], r["loja"]), nome=r["nome"], agora=r["agora"],
                    lido=r["lido"], minimo=r["minimo"]) for r in linhas if r["agora"]]
        out.sort(key=lambda x: x["agora"])
        return out[:150]
    finally:
        db.close()


def analise() -> dict:
    def calcular():
        import relatorio
        db = monitor.abrir_bd(cfg())
        try:
            r = relatorio.analisar(db)
        finally:
            db.close()
        return {k: r[k] for k in ("produtos", "por_loja", "achados", "diferencas", "n_diferencas", "data")}
    return Cache.obter("analise", calcular)


def desejos() -> list[dict]:
    def calcular():
        c = cfg()
        lista = carregar_desejos(DESEJOS)
        db = monitor.abrir_bd(c)
        try:
            calcular_alvos(db, lista, c)
            recentes = db.execute(
                """SELECT p.url, p.loja, p.nome, pc.preco FROM produtos p JOIN precos pc ON pc.url=p.url
                   WHERE p.ativo=1 AND pc.quando = (SELECT MAX(quando) FROM precos WHERE url=p.url) AND pc.quando >= ?""",
                (_iso(dias=3),),
            ).fetchall()
        finally:
            db.close()
        out = []
        for d in lista:
            melhor = None
            for url, loja, nome, preco in recentes:
                if nome and preco >= d.preco_minimo and d.reconhece(loja, nome) and (melhor is None or preco < melhor[3]):
                    melhor = (url, loja, nome, preco)
            out.append({
                "nome": d.nome, "alvo": d.alvo, "automatico": bool(d.alvo_auto and not d.fixo), "mediana": d.mediana,
                "minimo_30d": d.minimo_30d, "preco_maximo": d.preco_maximo,
                "melhor": dict(url=melhor[0], loja=NOMES_LOJA_BD.get(melhor[1], melhor[1]), nome=melhor[2], preco=melhor[3]) if melhor else None,
            })
        return out
    return Cache.obter("desejos", calcular)


def _blocos_desejos(texto: str) -> list[tuple[int, int, str]]:
    """(início, fim, nome) de cada bloco [[desejo]] no ficheiro."""
    pos = [m.start() for m in re.finditer(r"^\[\[desejo\]\]", texto, re.M)]
    blocos = []
    for i, ini in enumerate(pos):
        fim = pos[i + 1] if i + 1 < len(pos) else len(texto)
        # o bloco acaba antes de um comentário de secção ("# ====")
        sec = re.search(r"^# =+", texto[ini:fim], re.M)
        if sec:
            fim = ini + sec.start()
        m = re.search(r'^nome\s*=\s*"([^"]*)"', texto[ini:fim], re.M)
        blocos.append((ini, fim, m.group(1) if m else ""))
    return blocos


def juntar_desejo(nome: str, procurar: str, preco_maximo: float, excluir: str = "", roupa: bool = False) -> None:
    palavras = " ".join(procurar.split()) or nome
    bloco = f'\n[[desejo]]\nnome = {_toml(nome)}\nprocurar = [{_toml(palavras)}]\npreco_maximo = {float(preco_maximo):g}\n'
    if excluir.strip():
        bloco += f"excluir = {_toml(excluir.strip())}\n"
    if roupa:
        bloco += "desconto = 0.70\nabaixo_minimo = 0.15\n"
    texto = DESEJOS.read_text(encoding="utf-8") if DESEJOS.exists() else ""
    novo = texto.rstrip() + "\n" + bloco
    tomllib.loads(novo)
    DESEJOS.write_text(novo, encoding="utf-8")
    Cache.limpar()


def apagar_desejo(nome: str) -> bool:
    texto = DESEJOS.read_text(encoding="utf-8")
    for ini, fim, n in reversed(_blocos_desejos(texto)):
        if n == nome:
            antes, depois = texto[:ini].rstrip(), texto[fim:].lstrip()
            novo = antes + ("\n\n" + depois if depois else "\n")
            tomllib.loads(novo)
            DESEJOS.write_text(novo, encoding="utf-8")
            Cache.limpar()
            return True
    return False


def ignorados() -> list[dict]:
    db = bd()
    try:
        return [dict(url=u, nome=n or u, quando=q, loja=NOMES_LOJA_BD.get(l, l or "")) for u, n, q, l in db.execute(
            "SELECT i.url, i.nome, i.quando, p.loja FROM ignorados i LEFT JOIN produtos p ON p.url=i.url ORDER BY i.quando DESC")]
    finally:
        db.close()


def ignorar(url: str, ligar: bool = True) -> None:
    db = bd()
    try:
        if ligar:
            nome = (db.execute("SELECT nome FROM produtos WHERE url=?", (url,)).fetchone() or [url])[0]
            db.execute("INSERT OR REPLACE INTO ignorados VALUES (?,?,?)", (url, nome, datetime.now().isoformat(timespec="seconds")))
        else:
            db.execute("DELETE FROM ignorados WHERE url=?", (url,))
        db.commit()
    finally:
        db.close()
    Cache.limpar()


def manutencao_agora(o_que: str) -> dict:
    import manutencao
    db = monitor.abrir_bd(cfg())
    try:
        if o_que == "copia":
            destino = manutencao.copia_seguranca(db, cfg(), forcar=True)
            return {"ok": bool(destino), "pasta": str(destino or "")}
        return {"ok": manutencao.resumo_semanal(db, cfg(), forcar=True)}
    finally:
        db.close()


ATUALIZACAO: dict = {}


def ver_atualizacao(forcar: bool = False) -> dict:
    import atualizar
    if forcar or not ATUALIZACAO or time.time() - ATUALIZACAO.get("_quando", 0) > 6 * 3600:
        r = atualizar.verificar()
        r["_quando"] = time.time()
        ATUALIZACAO.clear()
        ATUALIZACAO.update(r)
    return {k: v for k, v in ATUALIZACAO.items() if k not in ("info", "_quando")}


def fazer_atualizacao() -> dict:
    import atualizar
    r = ver_atualizacao(forcar=True)
    if not r.get("disponivel"):
        return {"ok": False, "erro": r.get("erro") or "já tem a versão mais recente"}
    modo = atualizar.instalar(ATUALIZACAO["info"])
    threading.Timer(1.0, sair).start()  # fecha para o instalador / a versão nova poder arrancar
    return {"ok": True, "modo": modo}


def gerar_diagnostico() -> dict:
    import diagnostico
    db = monitor.abrir_bd(cfg())
    try:
        caminho = diagnostico.gerar(db, cfg())
    finally:
        db.close()
    if os.name == "nt":  # mostra o ficheiro no Explorador
        subprocess.Popen(["explorer", "/select,", caminho])
    return {"ok": True, "ficheiro": caminho}


def lojas() -> list[dict]:
    c = cfg()
    desligadas = set(c.get("lojas_desligadas", []))
    cats = categorias()
    db = bd()
    try:
        saude = {r[0]: (r[1], r[2], r[3]) for r in db.execute(
            "SELECT categoria, quando, produtos, erro FROM saude s WHERE quando = (SELECT MAX(quando) FROM saude WHERE categoria=s.categoria)")}
    finally:
        db.close()
    out = []
    for chave, nome, tipo, pref in LOJAS_APP:
        cs = []
        for cat in cats:
            if cat["nome"].lower().startswith(pref.lower()):
                q, n, e = saude.get(cat["nome"], (None, None, None))
                cs.append({"nome": cat["nome"][len(pref):].strip(" -") or cat["nome"], "url": cat["url"], "quando": q, "produtos": n, "erro": e})
        ok = sum(1 for x in cs if x["produtos"])
        lidas = sum(1 for x in cs if x["quando"])
        out.append({"chave": chave, "nome": nome, "tipo": tipo, "ligada": chave not in desligadas, "categorias": cs,
                    "ok": ok, "lidas": lidas, "produtos": sum(x["produtos"] or 0 for x in cs)})
    return out


def definicoes() -> dict:
    c = cfg()
    token = c.get("telegram_bot_token") or ""
    return {
        "telegram_configurado": bool(token and c.get("telegram_chat_id")),
        "telegram_chat_id": c.get("telegram_chat_id") or "",
        "telegram_token_fim": token[-4:] if token else "",
        "genero": c.get("genero", "ambos"),
        "tamanhos": c.get("tamanhos", []),
        "procura_automatica": c.get("procura_automatica", True),
        "intervalo_eletronica_min": c["intervalo_eletronica_min"],
        "intervalo_moda_min": c["intervalo_moda_min"],
        "intervalo_rapida_min": c["intervalo_rapida_min"],
        "lojas_em_paralelo": c["lojas_em_paralelo"],
        "so_erros_tocam": c["so_erros_tocam"],
        "comunidades": c["comunidades"],
        "avisar_promocoes": c.get("avisar_promocoes", True),
        "pontuacao_minima_promocao": c.get("pontuacao_minima_promocao", 35),
        "sinal_de_vida_diario": c.get("sinal_de_vida_diario", True),
        "confirmar_na_pagina": c.get("confirmar_na_pagina", True),
        "resumo_semanal": c.get("resumo_semanal", True),
        "copias_seguranca": c.get("copias_seguranca", True),
        "pasta_copias": c.get("pasta_copias", ""),
        "pasta_copias_efetiva": str(__import__("manutencao").pasta_copias(c)),
        "arranque_windows": _atalho_arranque().exists() if os.name == "nt" else False,
        "windows": os.name == "nt",
        "versao": VERSAO,
        "pasta_dados": str(DADOS),
    }


def gravar_definicoes(d: dict) -> None:
    valores = {}
    if d.get("telegram_bot_token"):
        valores["telegram_bot_token"] = d["telegram_bot_token"].strip()
    if "telegram_chat_id" in d:
        valores["telegram_chat_id"] = str(d["telegram_chat_id"]).strip()
    if d.get("genero") in ("homem", "mulher", "ambos"):
        valores["genero"] = d["genero"]
    if "tamanhos" in d:
        t = d["tamanhos"] if isinstance(d["tamanhos"], list) else str(d["tamanhos"]).replace(",", " ").split()
        valores["tamanhos"] = [str(x).strip().upper() for x in t if str(x).strip()]
    if "pasta_copias" in d:
        valores["pasta_copias"] = str(d["pasta_copias"]).strip()
    for k in ("procura_automatica", "avisar_promocoes", "sinal_de_vida_diario", "confirmar_na_pagina", "resumo_semanal", "copias_seguranca",
              "so_erros_tocam", "comunidades"):
        if k in d:
            valores[k] = bool(d[k])
    for k, lo, hi in (("intervalo_eletronica_min", 20, 1440), ("intervalo_moda_min", 30, 2880), ("intervalo_rapida_min", 0, 120), ("lojas_em_paralelo", 1, 6), ("pontuacao_minima_promocao", 0, 100)):
        if k in d:
            valores[k] = max(lo, min(hi, int(d[k])))
    if valores:
        gravar_config(valores)
    if "arranque_windows" in d and os.name == "nt":
        arranque_windows(bool(d["arranque_windows"]))


def ligar_loja(chave: str, ligada: bool) -> None:
    deslig = set(cfg().get("lojas_desligadas", []))
    (deslig.discard if ligada else deslig.add)(chave)
    gravar_config({"lojas_desligadas": sorted(deslig)})


def testar_telegram() -> bool:
    from deteccao import Alerta
    from lojas import Produto
    from notificar import _enviar_texto
    texto = "✅ Caça-Preços: os avisos chegam a este Telegram."
    return _enviar_texto(texto, cfg(), "Teste")


# ------------------------------------------------------------------------ Windows
def _pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def _atalho_arranque() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup/Caça-Preços.lnk"


def criar_atalho(destino: Path, argumentos: str) -> None:
    ps = (
        "$s=(New-Object -COM WScript.Shell).CreateShortcut($env:CP_LNK);"
        "$s.TargetPath=$env:CP_EXE;$s.Arguments=$env:CP_ARGS;$s.WorkingDirectory=$env:CP_DIR;"
        "$s.IconLocation=$env:CP_ICO;$s.Description='Caça-Preços';$s.Save()"
    )
    ico = PASTA / "app.ico"
    env = {**os.environ, "CP_LNK": str(destino), "CP_EXE": _pythonw(), "CP_ARGS": argumentos, "CP_DIR": str(PASTA),
           "CP_ICO": str(ico) if ico.exists() else r"%SystemRoot%\System32\shell32.dll,43"}
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], env=env,
                   creationflags=0x08000000, check=False)


def arranque_windows(ligar: bool) -> None:
    lnk = _atalho_arranque()
    if ligar:
        lnk.parent.mkdir(parents=True, exist_ok=True)
        criar_atalho(lnk, f'"{PASTA / "app.py"}" --fundo')
    elif lnk.exists():
        lnk.unlink()


def instalar_atalhos() -> None:
    """Chamado pelo instalar.bat: atalho no ambiente de trabalho + arranque com o Windows."""
    desktop = Path(os.environ.get("USERPROFILE", "")) / "Desktop"
    try:
        import ctypes.wintypes
        buf = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY (OneDrive incluído)
        if buf.value:
            desktop = Path(buf.value)
    except Exception:
        pass
    criar_atalho(desktop / "Caça-Preços.lnk", f'"{PASTA / "app.py"}"')
    arranque_windows(True)
    print(f"Atalhos criados: {desktop / 'Caça-Preços.lnk'} e arranque com o Windows.")


def abrir_janela(url: str) -> None:
    candidatos = []
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("PROGRAMFILES", ""), os.environ.get("LOCALAPPDATA", "")):
            candidatos += [Path(base) / "Microsoft/Edge/Application/msedge.exe", Path(base) / "Google/Chrome/Application/chrome.exe"]
    else:
        candidatos += [Path(p) for p in filter(None, (shutil.which("google-chrome"), shutil.which("chromium"), shutil.which("microsoft-edge")))]
    perfil = DADOS / ".janela"
    for exe in candidatos:
        if exe.exists():
            try:
                subprocess.Popen([str(exe), f"--app={url}", "--window-size=1320,880", f"--user-data-dir={perfil}",
                                  "--no-first-run", "--no-default-browser-check"])
                return
            except OSError:
                continue
    webbrowser.open(url)


# ------------------------------------------------------------------------ servidor
class Pedido(BaseHTTPRequestHandler):
    server_version = "CacaPrecos/1.0"

    def log_message(self, *a):  # sem ruído no app.log
        pass

    def _json(self, dados, estado=200):
        corpo = json.dumps(dados, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(estado)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _corpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except ValueError:
            return {}

    def _local(self) -> bool:
        # Só pedidos da própria janela (evita que outra página web mexa na app)
        origem = self.headers.get("Origin") or ""
        return not origem or origem.startswith(("http://127.0.0.1", "http://localhost"))

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                corpo = UI.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif u.path == "/favicon.ico" and (PASTA / "app.ico").exists():
                corpo = (PASTA / "app.ico").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/x-icon")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif u.path == "/api/ping":
                self._json({"app": "caca-precos"})
            elif u.path == "/api/estado":
                self._json({**MOTOR.estado(), **resumo()})
            elif u.path == "/api/ofertas":
                self._json(ofertas(int(q.get("dias", 14))))
            elif u.path == "/api/produto":
                self._json(produto(q.get("url", "")))
            elif u.path == "/api/pesquisa":
                self._json(pesquisa(q.get("q", "")))
            elif u.path == "/api/analise":
                self._json(analise())
            elif u.path == "/api/desejos":
                self._json(desejos())
            elif u.path == "/api/lojas":
                self._json(lojas())
            elif u.path == "/api/definicoes":
                self._json(definicoes())
            elif u.path == "/api/atualizacao":
                self._json(ver_atualizacao(q.get("forcar") == "1"))
            elif u.path == "/api/ignorados":
                self._json(ignorados())
            elif u.path == "/api/registo":
                self._json(list(MOTOR.linhas)[-250:] or _cauda_registo())
            else:
                self._json({"erro": "não existe"}, 404)
        except Exception as e:
            traceback.print_exc()
            self._json({"erro": str(e)}, 500)

    def do_POST(self):
        if not self._local():
            self._json({"erro": "proibido"}, 403)
            return
        u = urlparse(self.path)
        d = self._corpo()
        try:
            if u.path == "/api/procurar":
                tipo = d.get("tipo", "eletronica")
                tipos = ["eletronica", "moda"] if tipo == "tudo" else [tipo]
                self._json({"ok": any([MOTOR.pedir(t) for t in tipos])})
            elif u.path == "/api/cancelar":
                MOTOR.cancelar()
                self._json({"ok": True})
            elif u.path == "/api/definicoes":
                gravar_definicoes(d)
                self._json(definicoes())
            elif u.path == "/api/loja":
                ligar_loja(d["chave"], bool(d["ligada"]))
                self._json({"ok": True})
            elif u.path == "/api/desejos":
                juntar_desejo(d["nome"], d.get("procurar", ""), float(d["preco_maximo"]), d.get("excluir", ""), bool(d.get("roupa")))
                self._json({"ok": True})
            elif u.path == "/api/desejos/apagar":
                self._json({"ok": apagar_desejo(d["nome"])})
            elif u.path == "/api/ignorar":
                ignorar(d["url"], bool(d.get("ligar", True)))
                self._json({"ok": True})
            elif u.path == "/api/atualizar":
                self._json(fazer_atualizacao())
            elif u.path == "/api/diagnostico":
                self._json(gerar_diagnostico())
            elif u.path == "/api/abrir-dados":
                if os.name == "nt":
                    os.startfile(DADOS)  # noqa: S606
                self._json({"ok": True, "pasta": str(DADOS)})
            elif u.path == "/api/copia":
                self._json(manutencao_agora("copia"))
            elif u.path == "/api/semanal":
                self._json(manutencao_agora("semanal"))
            elif u.path == "/api/telegram/testar":
                self._json({"ok": testar_telegram()})
            elif u.path == "/api/sair":
                self._json({"ok": True})
                threading.Thread(target=sair, daemon=True).start()
            else:
                self._json({"erro": "não existe"}, 404)
        except Exception as e:
            traceback.print_exc()
            self._json({"erro": str(e)}, 400)


def _cauda_registo() -> list[str]:
    try:
        with open(REGISTO, encoding="utf-8", errors="replace") as f:
            return f.readlines()[-250:]
    except OSError:
        return []


SERVIDOR: ThreadingHTTPServer | None = None
BOT = None


def sair():
    MOTOR.parar.set()
    MOTOR.acordar.set()
    MOTOR.cancelar()
    time.sleep(0.5)
    if SERVIDOR:
        SERVIDOR.shutdown()


def ja_a_correr(porta: int) -> bool:
    try:
        with urlopen(f"http://127.0.0.1:{porta}/api/ping", timeout=2) as r:
            return json.loads(r.read()).get("app") == "caca-precos"
    except Exception:
        return False


def main():
    global SERVIDOR, BOT
    if "--fechar" in sys.argv:  # usado pelo instalador antes de substituir o programa
        porta = int(cfg().get("app_porta", 8765))
        try:
            from urllib.request import Request
            urlopen(Request(f"http://127.0.0.1:{porta}/api/sair", data=b"{}", method="POST"), timeout=5)
        except Exception:
            pass
        return
    if "--instalar-atalhos" in sys.argv:
        instalar_atalhos()
        return
    porta = int(cfg().get("app_porta", 8765))
    url = f"http://127.0.0.1:{porta}/"
    fundo = "--fundo" in sys.argv
    if "--depois-de-atualizar" in sys.argv:  # espera que a versão antiga feche
        for _ in range(30):
            if not ja_a_correr(porta):
                break
            time.sleep(1)
    if ja_a_correr(porta):
        if not fundo:
            abrir_janela(url)
        return
    SERVIDOR = ThreadingHTTPServer(("127.0.0.1", porta), Pedido)
    SERVIDOR.daemon_threads = True
    print(f"{datetime.now():%d/%m %H:%M} Caça-Preços a correr em {url}")
    threading.Thread(target=MOTOR.ciclo, daemon=True).start()
    threading.Thread(target=ciclo_comunidades, daemon=True).start()
    from telegram_bot import BotTelegram
    BOT = BotTelegram(cfg, lambda: monitor.abrir_bd(cfg()), MOTOR,
                      lambda nome, procurar, preco: juntar_desejo(nome, procurar, preco), MOTOR.parar,
                      extras={"pesquisa": pesquisa, "desejos": desejos, "lojas": lojas})
    threading.Thread(target=BOT.correr, daemon=True).start()
    if not fundo and "--sem-janela" not in sys.argv:
        threading.Timer(0.6, abrir_janela, args=(url,)).start()
    try:
        SERVIDOR.serve_forever()
    finally:
        MOTOR.parar.set()
        MOTOR.cancelar()


if __name__ == "__main__":
    main()
