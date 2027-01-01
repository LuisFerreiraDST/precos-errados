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
    def __init__(self, cfg_fn, bd_fn, motor, juntar_desejo, parar, extras: dict | None = None):
        self.extras = extras or {}   # funções da app: pesquisa, desejos, lojas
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

    def _responder(self, texto: str, botoes: list | None = None):
        _, chat = self._cred()
        dados = dict(chat_id=chat, text=texto[:4000], disable_web_page_preview=True)
        if botoes:
            dados["reply_markup"] = {"inline_keyboard": botoes}
        self._api("sendMessage", **dados)

    def _menu(self):
        """Lista de comandos que o Telegram mostra ao escrever "/"."""
        cmds = [("preco", "procurar o preço de um produto em todas as lojas"), ("ofertas", "as melhores das últimas 24 h"),
                ("desejos", "a lista de desejos e o melhor preço de cada"), ("desejo", "juntar: /desejo 120 superlight 2"),
                ("estado", "o que a app está a fazer"), ("procurar", "procurar eletrónica agora"), ("roupa", "procurar roupa agora"),
                ("parar", "parar a procura em curso"), ("lojas", "lojas a funcionar"), ("silenciados", "produtos silenciados"),
                ("semana", "resumo da semana"), ("ajuda", "ajuda")]
        self._api("setMyCommands", commands=[{"command": c, "description": d} for c, d in cmds])

    # ------------------------------------------------------------------ ciclo
    def correr(self):
        try:
            offset = int(OFFSET.read_text().strip())
        except (OSError, ValueError):
            offset = 0
        menu_feito = False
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
                if not menu_feito:
                    self._menu()
                    menu_feito = True
                from notificar import reenviar_pendentes
                reenviar_pendentes(self.cfg_fn())  # avisos que falharam (sem internet) seguem agora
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
        texto = (m.get("text") or "").strip()
        if not texto:
            return
        partes = texto.split(maxsplit=1)
        if partes[0].startswith("/"):
            self.comando(partes[0].split("@")[0].lower(), partes[1] if len(partes) > 1 else "")
        else:
            self.comando("/preco", texto)  # texto solto = procurar esse produto

    # ------------------------------------------------------------------ botões
    def botao(self, dados: str) -> str:
        acao, _, ident = dados.partition(":")
        if not ident.isdigit():
            return "Botão desconhecido"
        db = self.bd_fn()
        if acao == "vol":
            try:
                r = db.execute("SELECT nome FROM ignorados WHERE rowid=?", (int(ident),)).fetchone()
                db.execute("DELETE FROM ignorados WHERE rowid=?", (int(ident),))
                db.commit()
                return f"🔔 Volta a avisar: {(r[0] if r else '')[:120]}"
            finally:
                db.close()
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
    def comando(self, cmd: str, arg: str = ""):
        if cmd == "/preco":
            self._responder(self._preco(arg) if arg.strip() else "Escreva o que procura, ex.: /preco rtx 5070\n(ou só o nome, sem comando)")
        elif cmd == "/desejo":
            self._responder(self._juntar_desejo(arg))
        elif cmd == "/desejos":
            self._responder(self._desejos())
        elif cmd == "/lojas":
            self._responder(self._lojas())
        elif cmd == "/silenciados":
            self._silenciados()
        elif cmd in ("/parar", "/cancelar"):
            self.motor.cancelar()
            self._responder("⏹ Procura parada.")
        elif cmd in ("/procurar", "/eletronica"):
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
                linhas.append(f"Em curso: {dict(eletronica='eletrónica', moda='roupa', rapida='ronda rápida')[a['tipo']]}, "
                              f"{a['feitas']}/{a['total']} categorias ({a['categoria']})")
            else:
                linhas.append("Sem procura em curso.")
            for t, nome in (("eletronica", "eletrónica"), ("moda", "roupa"), ("rapida", "ronda rápida")):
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
                "/preco rtx 5070 – preço atual em todas as lojas (ou escreva só o nome)\n"
                "/desejos – lista de desejos e o melhor preço agora\n"
                "/desejo 120 superlight 2 – juntar à lista (alvo automático)\n"
                "/lojas – lojas a funcionar · /silenciados · /parar\n"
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

    # ------------------------------------------------------------------ respostas
    def _preco(self, termo: str) -> str:
        f = self.extras.get("pesquisa")
        if not f:
            return "Pesquisa indisponível."
        r = f(termo)[:10]
        if not r:
            return f"Não encontrei \"{termo}\" nas lojas lidas. Tente menos palavras (ex.: \"superlight 2\")."
        linhas = [f"🔎 {termo} — {len(r)} mais baratos agora:"]
        for p in r:
            minimo = p.get("minimo")
            extra = f" (mín. 30 dias {minimo:.2f} €)" if minimo and minimo < p["agora"] - 0.01 else " (o mais baixo do mês)"
            linhas.append(f"\n{p['agora']:.2f} € · {p['loja']}{extra}\n{p['nome'][:80]}\n{p['url'].split('#')[0]}")
        return "\n".join(linhas)

    def _juntar_desejo(self, arg: str) -> str:
        m = re.search(r"(\d+(?:[.,]\d{1,2})?)\s*€?", arg)
        nome = re.sub(r"(\d+(?:[.,]\d{1,2})?)\s*€?", "", arg, count=1).strip(" -,") if m else arg.strip()
        if not m or not nome:
            return "Use: /desejo 120 superlight 2   (preço máximo e nome; o alvo passa a automático com o histórico)"
        preco = float(m.group(1).replace(",", "."))
        self.juntar_desejo(nome[:70], palavras_chave(nome) or nome, preco)
        return f"⭐ Juntado: {nome} (até {preco:.2f} €; depois o alvo passa a ser calculado com os preços de todas as lojas)"

    def _desejos(self) -> str:
        f = self.extras.get("desejos")
        if not f:
            return "Indisponível."
        lista = f()
        if not lista:
            return "A lista de desejos está vazia. Junte com /desejo 120 superlight 2"
        def chave(d):
            m = d.get("melhor")
            return (0 if m and m["preco"] <= d["alvo"] else 1, (m["preco"] / d["alvo"]) if m and d["alvo"] else 9)
        linhas = ["🎯 Lista de desejos (mais perto do alvo primeiro):"]
        for d in sorted(lista, key=chave)[:25]:
            m = d.get("melhor")
            if m:
                estado = "🎯 NO ALVO" if m["preco"] <= d["alvo"] else f"faltam {m['preco'] - d['alvo']:.0f} €"
                linhas.append(f"• {d['nome']}: {m['preco']:.2f} € na {m['loja']} (alvo {d['alvo']:.0f} €, {estado})")
            else:
                linhas.append(f"• {d['nome']}: ainda não visto (alvo {d['alvo']:.0f} €)")
        return "\n".join(linhas)

    def _lojas(self) -> str:
        f = self.extras.get("lojas")
        if not f:
            return "Indisponível."
        linhas = ["🏬 Lojas (categorias com produtos na última leitura):"]
        for l in f():
            if not l["ligada"]:
                linhas.append(f"⚪ {l['nome']}: desligada")
            elif not l["lidas"]:
                linhas.append(f"⚪ {l['nome']}: ainda não lida")
            else:
                ic = "🟢" if l["ok"] == len(l["categorias"]) else ("🟡" if l["ok"] else "🔴")
                linhas.append(f"{ic} {l['nome']}: {l['ok']}/{len(l['categorias'])} · {l['produtos']} preços")
        return "\n".join(linhas)

    def _silenciados(self):
        db = self.bd_fn()
        try:
            linhas = db.execute("SELECT rowid, nome FROM ignorados ORDER BY quando DESC LIMIT 20").fetchall()
        finally:
            db.close()
        if not linhas:
            self._responder("Não há produtos silenciados.")
            return
        texto = "🔕 Silenciados (carregue em 🔔 n para voltar a avisar):\n" + "\n".join(
            f"{i}. {(n or '')[:70]}" for i, (_, n) in enumerate(linhas, 1))
        teclas = [{"text": f"🔔 {i}", "callback_data": f"vol:{rid}"} for i, (rid, _) in enumerate(linhas, 1)]
        self._responder(texto, [teclas[i:i + 5] for i in range(0, len(teclas), 5)])
