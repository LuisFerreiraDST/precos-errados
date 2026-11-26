"""Envio de avisos: Telegram (recomendado), ntfy.sh e consola."""
from __future__ import annotations

import os

import requests

from deteccao import Alerta

NOMES_LOJA = {
    "worten": "Worten", "radiopopular": "Radio Popular", "fnac": "Fnac",
    "urbanproject": "Urban Project", "tommy": "Tommy Hilfiger (loja oficial)", "amazon": "Amazon Espanha",
    "globaldata": "Globaldata", "castro": "Castro Electrónica",
}


def formatar(a: Alerta) -> str:
    p = a.produto
    linhas = [f"🚨 Possível erro de preço: {NOMES_LOJA.get(p.loja, p.loja)}", p.nome]
    if p.tamanho:
        linhas.append(f"Tamanho: {p.tamanho}")
    linhas.append(f"Agora: {p.preco:.2f} €")
    if a.preco_normal:
        linhas.append(f"Normal: {a.preco_normal:.2f} € (-{a.desconto:.0%})")
    linhas.append(f"Motivo: {a.motivo}")
    if p.nota:
        linhas.append(p.nota)
    linhas.append(p.url.split("#")[0])
    return "\n".join(linhas)


def enviar(alertas: list[Alerta], cfg: dict) -> None:
    for a in alertas:
        texto = formatar(a)
        print(texto, "\n")

        token = os.environ.get("TELEGRAM_BOT_TOKEN") or cfg.get("telegram_bot_token")
        chat = os.environ.get("TELEGRAM_CHAT_ID") or cfg.get("telegram_chat_id")
        if token and chat:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat, "text": texto, "disable_web_page_preview": False},
                timeout=20,
            )
            if not r.ok:
                print(f"[aviso] Telegram falhou: {r.status_code} {r.text[:200]}")

        topico = os.environ.get("NTFY_TOPIC") or cfg.get("ntfy_topic")
        if topico:
            r = requests.post(
                f"https://ntfy.sh/{topico}",
                data=texto.encode("utf-8"),
                headers={"Title": "Preço errado?", "Click": a.produto.url, "Priority": "high"},
                timeout=20,
            )
            if not r.ok:
                print(f"[aviso] ntfy falhou: {r.status_code}")
