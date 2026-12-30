"""
Botões e comandos do Telegram, tratados pela app no computador.

Cada aviso traz botões ("🔕 Não me interessa", "⭐ Juntar aos desejos"). Quando se
carrega num, o Telegram guarda o clique até alguém o ir buscar: a app vai buscá-los
(getUpdates, sem servidor nem nada aberto para a internet) e trata deles.

Só são aceites cliques e comandos vindos do chat configurado (telegram_chat_id).

Comandos: /estado  /procurar  /roupa  /ofertas  /semana  /ajuda
"""
from __future__ import annotations

import json
import re
import time
import traceback
import unicodedata
from pathlib import Path

import requests

PASTA = Path(__file__).resolve().parent
from dados import DADOS  # noqa: E402
OFFSET = DADOS / ".telegram_offset"

_PALAVRAS_FORA = {
    "de", "da", "do", "das", "dos", "para", "com", "e", "o", "a", "os", "as", "em", "cor", "the", "and", "with",
    "for", "y", "con", "el", "la", "los", "las", "por", "sem", "novo", "nova", "edicao", "edition", "gaming", "gamer",
}


def palavras_chave(nome: str, maximo: int = 6) -> str:
    """'Rato Gaming Logitech G Pro X Superlight 2 - Preto' -> 'rato logitech pro superlight 2' (aprox.)"""
    t = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    t = re.split(r"\s[-–|(]\s?", t)[0] if len(t) > 30 else t
    ps = [w for w in re.sub(r"[^a-z0-9]+", " ", t).split() if w not in _PALAVRAS_FORA and (len(w) > 1 or w.isdigit())]
    return " ".join(ps[:maximo])


class BotTelegram:
    def __init__(self, cfg_fn, bd_fn, motor, juntar_desejo, parar):
        self.cfg_fn = cfg_fn
        self.bd_fn = bd_fn
        self.motor = motor
        self.juntar_desejo = juntar_desejo
        self.parar = parar
        self.ativo = False
        self.erro: str | None = None

    # ------------------------------------------------------------------ Telegram
    def _cred(self):
        c = self.cfg_fn()
        return c.get("telegram_bot_token") or "", str(c.get("telegram_chat_id") or "")

    def _api(self, metodo: str, **dados):
        token, _ = self._cred()
        r = requests.post(f"https://api.telegram.org/bot{token}/{metodo}", json=dados, timeout=70)
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else {"ok": False}

    def _responder(self, texto: str):
        _, chat = self._cred()
        self._api("sendMessage", chat_id=chat, text=texto[:4000], disable_web_page_preview=True)

    # ------------------------------------------------------------------ ciclo
    def correr(self):
        try:
            offset = int(OFFSET.read_text().strip())
        except (OSError, ValueError):
            offset = 0
        while not self.parar.is_set():
            token, chat = self._cred()
            if not token or not chat:
                self.ativo = False
                self.parar.wait(60)
                continue
            try:
                r = self._api("getUpdates", offset=offset, timeout=50, allowed_updates=["message", "callback_query"])
                if not r.get("ok"):
                    # 409: há outro programa a ler o mesmo bot (ex.: a app aberta noutro PC)
                    self.ativo = False
                    self.erro = str(r.get("description") or "Telegram recusou")[:200]
                    self.parar.wait(60)
                    continue
                self.ativo, self.erro = True, None
                for u in r.get("result", []):
                    offset = max(offset, u["update_id"] + 1)
                    try:
                        self.tratar(u, chat)
                    except Exception:
                        traceback.print_exc()
                    OFFSET.write_text(str(offset))
            except requests.RequestException as e:
                self.ativo = False
                self.erro = f"sem ligação ao Telegram ({type(e).__name__})"
                self.parar.wait(30)
            except Exception:
                traceback.print_exc()
                self.parar.wait(30)

    def tratar(self, u: dict, chat: str):
        if "callback_query" in u:
            cq = u["callback_query"]
            de = str((cq.get("message") or {}).get("chat", {}).get("id") or cq.get("from", {}).get("id"))
            if de != chat:
                self._api("answerCallbackQuery", callback_query_id=cq["id"], text="Não autorizado")
                return
            texto = self.botao(cq.get("data") or "")
            self._api("answerCallbackQuery", callback_query_id=cq["id"], text=texto[:190])
            return
        m = u.get("message") or {}
        if str(m.get("chat", {}).get("id")) != chat:
            return  # outras pessoas a falar com o bot: ignorar
        cmd = (m.get("text") or "").strip().split()[0].split("@")[0].lower() if m.get("text") else ""
        if cmd:
            self.comando(cmd)

    # ------------------------------------------------------------------ botões
    def botao(self, dados: str) -> str:
        acao, _, ident = dados.partition(":")
        if not ident.isdigit():
            return "Botão desconhecido"
        db = self.bd_fn()
        try:
            r = db.execute("SELECT a.url, a.preco, p.nome FROM alertas a JOIN produtos p ON p.url=a.url WHERE a.rowid=?",
                           (int(ident),)).fetchone()
            if not r:
                return "Este aviso já não existe (foi apagado ao fim de 60 dias)"
            url, preco, nome = r[0], r[1], r[2] or r[0]
            if acao == "ign":
                db.execute("INSERT OR REPLACE INTO ignorados VALUES (?,?,?)", (url, nome, time.strftime("%Y-%m-%dT%H:%M:%S")))
                db.commit()
                return f"🔕 Não volta a avisar: {nome[:120]}"
            if acao == "des":
                procurar = palavras_chave(nome)
                alvo = round(preco * 0.95, 2)
                self.juntar_desejo(nome[:70], procurar, alvo)
                return f"⭐ Juntado aos desejos (alvo automático; até lá {alvo:.2f} €)"
        finally:
            db.close()
        return "Botão desconhecido"

    # ------------------------------------------------------------------ comandos
    def comando(self, cmd: str):
        if cmd in ("/procurar", "/eletronica"):
            ok = self.motor.pedir("eletronica")
            self._responder("🔎 Procura de eletrónica iniciada." if ok else "Já há uma procura de eletrónica em curso ou na fila.")
        elif cmd == "/roupa":
            ok = self.motor.pedir("moda")
            self._responder("🔎 Procura de roupa iniciada." if ok else "Já há uma procura de roupa em curso ou na fila.")
        elif cmd == "/estado":
            e = self.motor.estado()
            linhas = ["🟢 Caça-Preços a correr no computador"]
            a = e.get("a_procurar")
            if a:
                linhas.append(f"A procurar {('eletrónica' if a['tipo'] == 'eletronica' else 'roupa')}: "
                              f"{a['feitas']}/{a['total']} categorias ({a['categoria']})")
            else:
                linhas.append("Sem procura em curso.")
            for t, nome in (("eletronica", "eletrónica"), ("moda", "roupa")):
                p = self.motor.proxima(t)
                if p:
                    linhas.append(f"Próxima de {nome}: {time.strftime('%H:%M', time.localtime(max(p, time.time())))}")
            self._responder("\n".join(linhas))
        elif cmd == "/ofertas":
            self._responder(self._ofertas())
        elif cmd == "/semana":
            from manutencao import resumo_semanal
            db = self.bd_fn()
            try:
                resumo_semanal(db, self.cfg_fn(), forcar=True)
            finally:
                db.close()
        elif cmd in ("/ajuda", "/start", "/help"):
            self._responder(
                "Caça-Preços — comandos:\n"
                "/estado – o que a app está a fazer\n"
                "/procurar – procurar eletrónica agora\n"
                "/roupa – procurar roupa agora\n"
                "/ofertas – as melhores das últimas 24 h\n"
                "/semana – resumo da semana\n\n"
                "Nos avisos: 🔕 silencia esse produto, ⭐ junta-o à lista de desejos.")

    def _ofertas(self) -> str:
        from datetime import datetime, timedelta, timezone
        desde = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        db = self.bd_fn()
        try:
            linhas = db.execute(
                """SELECT p.nome, a.preco, a.pontuacao, a.url FROM alertas a JOIN produtos p ON p.url=a.url
                   WHERE a.quando >= ? AND a.pontuacao IS NOT NULL
                     AND COALESCE(a.confirmado,'') NOT IN ('diferente') AND a.url NOT IN (SELECT url FROM ignorados)
                   ORDER BY a.pontuacao DESC LIMIT 8""", (desde,)).fetchall()
        finally:
            db.close()
        if not linhas:
            return "Nada de especial nas últimas 24 h."
        return "⭐ Melhores das últimas 24 h:\n\n" + "\n\n".join(
            f"{n}/100 · {pr:.2f} € · {(nome or '')[:70]}\n{u.split('#')[0]}" for nome, pr, n, u in linhas)
