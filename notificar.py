"""Envio de avisos: Telegram (recomendado), ntfy.sh e consola."""
from __future__ import annotations

import os

import requests

from deteccao import Alerta

NOMES_LOJA = {
    "worten": "Worten", "radiopopular": "Radio Popular", "fnac": "Fnac",
    "urbanproject": "Urban Project", "tommy": "Tommy Hilfiger (loja oficial)", "amazon": "Amazon Espanha",
    "globaldata": "Globaldata", "castro": "Castro Electrónica", "auchan": "Auchan", "tek4life": "Tek4life",
    "darty": "Darty", "ldlc": "LDLC Espanha",
    "pcdiga": "PCDiga", "pccomponentes": "PCComponentes", "chip7": "Chip7", "novoatalho": "Novo Atalho",
    "logitech": "Logitech G (loja oficial ES)", "samsung": "Samsung (loja oficial)",
    "coolmod": "Coolmod (Espanha)", "mediamarkt": "MediaMarkt Espanha", "sprintersports": "Sport Zone",
    "inforpor": "Inforpor", "pcmontagens": "PCMontagens", "alientech": "Alientech", "redcomputer": "Redcomputer", "konig": "König",
}


def _estrelas(n: int | None) -> str:
    if n is None:
        return ""
    return "⭐" * max(1, min(5, round(n / 20))) + f" {n}/100"


def formatar(a: Alerta) -> str:
    p = a.produto
    loja = NOMES_LOJA.get(p.loja, p.loja)
    if a.nivel == "alvo":
        linhas = [f"🎯 Preço-alvo atingido: {loja}", p.nome]
        if p.tamanho:
            linhas.append(f"Tamanho: {p.tamanho}")
        linhas.append(f"Agora: {p.preco:.2f} € (o seu alvo: até {a.preco_normal:.2f} €)")
        if "mediana" in a.motivo:
            linhas.append(a.motivo.split("(", 1)[1].rstrip(")"))
        if p.preco_referencia:
            linhas.append(f"Preço de referência da loja: {p.preco_referencia:.2f} €")
        if p.nota:
            linhas.append(p.nota)
        linhas += _linha_confirmacao(a)
        linhas.append(p.url.split("#")[0])
        return "\n".join(linhas)
    linhas = [f"🚨 Possível erro de preço: {loja}", p.nome]
    if p.tamanho:
        linhas.append(f"Tamanho: {p.tamanho}")
    linhas.append(f"Agora: {p.preco:.2f} €")
    if a.preco_normal:
        linhas.append(f"Normal: {a.preco_normal:.2f} € (-{a.desconto:.0%})")
    linhas.append(f"Motivo: {a.motivo}")
    if a.pontuacao is not None:
        linhas.append(f"Nota: {_estrelas(a.pontuacao)}")
        for r in (a.razoes or [])[:4]:
            linhas.append(f" • {r}")
    if p.nota and not (a.confirmado == "confirmado" and "confirm" in p.nota.lower()):
        linhas.append(p.nota)
    linhas += _linha_confirmacao(a)
    linhas.append(p.url.split("#")[0])
    return "\n".join(linhas)


def _linha_confirmacao(a: Alerta) -> list[str]:
    if a.confirmado == "confirmado":
        return [f"✅ Preço {a.nota_confirmacao}"]
    if a.confirmado == "esgotado":
        return ["⚠️ A página diz que está esgotado (pode voltar a qualquer momento)"]
    if a.confirmado == "desconhecido":
        return [f"❔ Não confirmado: {a.nota_confirmacao}"]
    return []


def _botoes_alerta(a: Alerta) -> list[list[dict]]:
    """Botões por baixo de um aviso: abrir, silenciar, juntar aos desejos."""
    linha1 = [{"text": "🛒 Abrir na loja", "url": a.produto.url.split("#")[0]}]
    if not a.id:
        return [linha1]
    linha2 = [{"text": "🔕 Não me interessa", "callback_data": f"ign:{a.id}"}]
    if a.nivel != "alvo":
        linha2.append({"text": "⭐ Juntar aos desejos", "callback_data": f"des:{a.id}"})
    return [linha1, linha2]


def _enviar_texto(texto: str, cfg: dict, titulo: str, url_click: str | None = None, prioridade: str = "high",
                  botoes: list[list[dict]] | None = None) -> bool:
    """Envia por Telegram e/ou ntfy. Devolve True se pelo menos um canal aceitou a mensagem."""
    entregue = False
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or cfg.get("telegram_bot_token")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id")
    topico = os.environ.get("NTFY_TOPIC") or cfg.get("ntfy_topic")
    if not (token and chat) and not topico:
        print("[aviso] MENSAGEM NÃO ENVIADA: Telegram não configurado "
              f"(token {'ok' if token else 'EM FALTA'}, chat_id {'ok' if chat else 'EM FALTA'}). "
              "Preencha telegram_bot_token e telegram_chat_id em config.toml.")
    if token and chat:
        silencio = prioridade != "high" and cfg.get("so_erros_tocam", True)
        estado = _telegram(token, chat, texto, botoes, silencio)
        if estado == "ok":
            entregue = True
        elif estado == "repetir":
            # Sem internet ou Telegram em baixo: fica na fila e segue mais tarde (a app tenta de minuto a minuto)
            _guardar_pendente(texto, botoes, silencio)
            entregue = True

    if topico:
        cab = {"Title": titulo, "Priority": prioridade}
        if url_click:
            cab["Click"] = url_click
        try:
            r = requests.post(f"https://ntfy.sh/{topico}", data=texto.encode("utf-8"), headers=cab, timeout=20)
            if r.ok:
                entregue = True
            else:
                print(f"[aviso] ntfy falhou: {r.status_code}")
        except requests.RequestException as e:
            print(f"[aviso] ntfy falhou: {e}")
    return entregue


_ultimo_envio = [0.0]


def _telegram(token: str, chat: str, texto: str, botoes=None, silencio: bool = False) -> str:
    """'ok', 'repetir' (falha passageira) ou 'falhou' (ex.: token errado)."""
    import time
    dados = {"chat_id": chat, "text": texto[:4096], "disable_web_page_preview": True,
             "disable_notification": silencio}
    if botoes:
        dados["reply_markup"] = {"inline_keyboard": botoes}
    for tentativa in range(3):
        espera = 1.1 - (time.time() - _ultimo_envio[0])  # o Telegram aceita ~1 mensagem por segundo por chat
        if espera > 0:
            time.sleep(espera)
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=dados, timeout=20)
        except requests.RequestException as e:
            print(f"[aviso] Telegram sem ligação: {type(e).__name__}")
            time.sleep(3)
            continue
        _ultimo_envio[0] = time.time()
        if r.ok:
            return "ok"
        if r.status_code == 429:  # demasiadas mensagens: o Telegram diz quanto esperar
            try:
                time.sleep(min(60, int(r.json()["parameters"]["retry_after"]) + 1))
            except (ValueError, KeyError, TypeError):
                time.sleep(5)
            continue
        if r.status_code >= 500:
            time.sleep(3)
            continue
        if r.status_code == 400 and botoes and "button" in r.text.lower():
            dados.pop("reply_markup", None)  # um botão inválido não impede o aviso
            continue
        print(f"[aviso] Telegram recusou: {r.status_code} {r.text[:200]}")
        return "falhou"
    return "repetir"


def _pendentes():
    from dados import DADOS
    return DADOS / "telegram_pendentes.jsonl"


def _guardar_pendente(texto: str, botoes=None, silencio: bool = False) -> None:
    import json
    from datetime import datetime
    try:
        with open(_pendentes(), "a", encoding="utf-8") as f:
            f.write(json.dumps({"quando": datetime.now().strftime("%d/%m %H:%M"), "texto": texto, "botoes": botoes, "silencio": silencio},
                               ensure_ascii=False) + "\n")
        print("[aviso] Telegram indisponível: a mensagem fica guardada e segue quando houver ligação")
    except OSError:
        pass


def reenviar_pendentes(cfg: dict) -> int:
    """Envia as mensagens que ficaram na fila. Devolve quantas seguiram."""
    import json
    import os as _os
    caminho = _pendentes()
    if not caminho.exists():
        return 0
    token = _os.environ.get("TELEGRAM_BOT_TOKEN") or cfg.get("telegram_bot_token")
    chat = _os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id")
    if not (token and chat):
        return 0
    trabalho = caminho.with_suffix(".a-enviar")
    try:
        if not trabalho.exists():
            caminho.replace(trabalho)  # o que chegar entretanto vai para um ficheiro novo
        linhas = trabalho.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    enviados, falta = 0, []
    for i, l in enumerate(linhas):
        try:
            m = json.loads(l)
        except ValueError:
            continue
        texto = f"⏰ (de {m.get('quando', '?')}, sem ligação na altura)\n" + m["texto"]
        if _telegram(token, chat, texto, m.get("botoes"), m.get("silencio", False)) == "repetir":
            falta = linhas[i:]
            break
        enviados += 1
    try:
        if falta:
            trabalho.write_text("\n".join(falta) + "\n", encoding="utf-8")
        else:
            trabalho.unlink()
    except OSError:
        pass
    return enviados


def estado_envio(cfg: dict) -> str:
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or cfg.get("telegram_bot_token")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id")
    if not token or not chat:
        return "Telegram NÃO configurado: preencha telegram_bot_token e telegram_chat_id em config.toml"
    return f"Telegram configurado (chat {chat})"


def enviar(alertas: list[Alerta], cfg: dict) -> None:
    """Possíveis erros: uma mensagem por produto, enviada logo."""
    for a in alertas:
        texto = formatar(a)
        print(texto, "\n")
        _enviar_texto(texto, cfg, "Preço errado?", a.produto.url.split("#")[0], botoes=_botoes_alerta(a))


def enviar_desejos(desejos: list[tuple[str, Alerta, int]], cfg: dict) -> None:
    """Preços-alvo: uma só mensagem por procura, com o produto mais barato de cada desejo."""
    if not desejos:
        return
    desejos = sorted(desejos, key=lambda d: d[1].produto.preco / (d[1].preco_normal or d[1].produto.preco))
    for k in range(0, len(desejos), 12):
        blocos, teclas = [f"🎯 {len(desejos)} desejo(s) ao preço-alvo" if k == 0 else "🎯 (continuação)"], []
        for i, (nome, a, outros) in enumerate(desejos[k:k + 12], k + 1):
            p = a.produto
            blocos.append(f"{i}. {nome}: {p.preco:.2f} € (alvo {a.preco_normal:.2f} €) " + ("✅ " if a.confirmado == "confirmado" else "")
                          + f"· {NOMES_LOJA.get(p.loja, p.loja)}\n   {p.nome[:80]}" + (f"\n   e mais {outros} ao preço-alvo" if outros else "")
                          + f"\n   {p.url.split('#')[0]}")
            if a.id:
                teclas.append({"text": f"🔕 {i}", "callback_data": f"ign:{a.id}"})
        texto = "\n\n".join(blocos)
        print(texto, "\n")
        _enviar_texto(texto, cfg, "Preço-alvo", prioridade="default",
                      botoes=[teclas[j:j + 5] for j in range(0, len(teclas), 5)] or None)


def enviar_resumo(promocoes: list[Alerta], cfg: dict) -> None:
    """Promoções fortes: uma só mensagem no fim da leitura, maiores descontos primeiro."""
    if not promocoes:
        return
    # Ordenadas pela nota (junta todas as provas), não só pelo desconto
    promocoes = sorted(promocoes, key=lambda a: (a.pontuacao or 0, a.desconto or 0), reverse=True)
    mostradas = promocoes[: cfg.get("max_promocoes_resumo", 25)]
    blocos = []
    for i, a in enumerate(mostradas, 1):
        p = a.produto
        tam = f" [{p.tamanho}]" if p.tamanho else ""
        normal = a.preco_justo or a.preco_normal
        desc = 1 - p.preco / normal if normal else (a.desconto or 0)
        linhas = [
            f"{i}. {_estrelas(a.pontuacao)}  -{desc:.0%} {NOMES_LOJA.get(p.loja, p.loja)}: {p.nome[:70]}{tam}",
            f"   {p.preco:.2f} € (justo ~{normal:.2f} €)" + (" ✅" if a.confirmado == "confirmado" else ""),
        ]
        if a.razoes:
            linhas.append("   " + a.razoes[0][:110])
        linhas.append(f"   {p.url.split('#')[0]}")
        blocos.append("\n".join(linhas))
    cabecalho = f"🔥 {len(promocoes)} promoções fortes (melhor nota primeiro)"
    if len(promocoes) > len(mostradas):
        cabecalho += f" (as {len(mostradas)} maiores)"
    print(cabecalho)
    print("\n".join(blocos), "\n")

    # O Telegram aceita até 4096 caracteres por mensagem: dividir se for preciso
    partes, atual = [], cabecalho
    for b in blocos:
        if len(atual) + len(b) + 2 > 3900:
            partes.append(atual)
            atual = ""
        atual += ("\n\n" if atual else "") + b
    partes.append(atual)
    # Botões "🔕 n" (silenciar a promoção n) no fim da última mensagem
    teclas = [{"text": f"🔕 {i}", "callback_data": f"ign:{a.id}"} for i, a in enumerate(mostradas, 1) if a.id]
    teclado = [teclas[i:i + 5] for i in range(0, len(teclas), 5)]
    if teclado:
        partes[-1] += "\n\n🔕 n = não me interessa (não volta a avisar sobre esse produto)"
    for j, parte in enumerate(partes):
        ultimo = j == len(partes) - 1
        _enviar_texto(parte, cfg, "Promoções fortes", prioridade="default", botoes=teclado if ultimo and teclado else None)


def enviar_avaria(categoria: str, erro: str | None, cfg: dict) -> None:
    """Uma categoria deixou de devolver produtos: a loja mudou o site ou está a bloquear."""
    texto = (
        f"⚠️ Avaria: \"{categoria}\" deu 0 produtos nas duas últimas leituras.\n"
        "A loja pode ter mudado o site ou estar a bloquear o acesso. Enquanto isto durar, "
        "esta categoria não está a ser vigiada."
    )
    if erro:
        texto += f"\nErro: {erro}"
    print(texto, "\n")
    _enviar_texto(texto, cfg, "Avaria no monitor", prioridade="default")


def enviar_sinal_de_vida(estatisticas: dict, cfg: dict) -> None:
    """Uma mensagem por dia a confirmar que o monitor está a correr."""
    linhas = [
        "🟢 Monitor de preços ativo",
        f"Últimas 24 h: {estatisticas['leituras']} leituras, {estatisticas['produtos']} preços lidos",
        f"Possíveis erros: {estatisticas['erros']}  ·  Promoções fortes: {estatisticas['promocoes']}",
    ]
    if estatisticas.get("sem_produtos"):
        linhas.append("Sem produtos na última leitura: " + ", ".join(estatisticas["sem_produtos"][:8]))
    texto = "\n".join(linhas)
    print(texto, "\n")
    _enviar_texto(texto, cfg, "Monitor ativo", prioridade="low")


def enviar_resumo_semanal(d: dict, cfg: dict) -> bool:
    """Domingo: o melhor da semana."""
    linhas = ["📅 Resumo da semana",
              f"Possíveis erros: {d['erros']}  ·  Promoções fortes: {d['promocoes']}  ·  Preços-alvo: {d['alvos']}"]
    if d["descidas"]:
        linhas.append("\n📉 Maiores descidas face ao mês anterior:")
        for x in d["descidas"][:6]:
            linhas.append(f"• -{x['desc']:.0%} {NOMES_LOJA.get(x['loja'], x['loja'])}: {x['nome'][:60]}\n"
                          f"   {x['preco']:.2f} € (antes ~{x['antes']:.2f} €)  {x['url'].split('#')[0]}")
    if d["melhores"]:
        linhas.append("\n⭐ Melhores notas da semana:")
        for x in d["melhores"]:
            linhas.append(f"• {x['nota']}/100 {NOMES_LOJA.get(x['loja'], x['loja'])}: {x['nome'][:60]} — {x['preco']:.2f} €")
    if d["desejos"]:
        linhas.append("\n🎯 Desejos mais perto do alvo:")
        for x in d["desejos"]:
            estado = "NO ALVO" if x["falta"] <= 0 else f"faltam {x['falta']:.0%}"
            linhas.append(f"• {x['desejo']}: {x['preco']:.2f} € na {NOMES_LOJA.get(x['loja'], x['loja'])} "
                          f"(alvo {x['alvo']:.2f} €, {estado})")
    if len(linhas) == 2:
        linhas.append("Semana calma: nada de especial a assinalar.")
    texto = "\n".join(linhas)[:4000]
    print(texto, "\n")
    return _enviar_texto(texto, cfg, "Resumo semanal", prioridade="low")
