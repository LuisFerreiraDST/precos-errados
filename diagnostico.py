"""
Pacote de diagnóstico para afinar os limites com dados reais.

Gera Caca-Precos-diagnostico-AAAA-MM-DD.zip na pasta de dados com:
- monitor.log (últimas 6000 linhas) e app.log (últimas 1500);
- resumo.json: versão, definições SEM o token e o chat do Telegram, leituras por categoria
  (7 dias), avisos dos últimos 30 dias com nota, razões e confirmação, histórico diário dos
  produtos avisados, número de produtos por loja e desejos.
Qualquer coisa com o formato de um token de bot do Telegram é apagada do texto.
"""
from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime, timedelta, timezone

from dados import DADOS, VERSAO

_TOKEN = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b")
_PRIVADO = {"telegram_bot_token", "telegram_chat_id", "ntfy_topic"}


def _cauda(caminho, n: int) -> str:
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return ""


def gerar(db, cfg: dict) -> str:
    agora = datetime.now(timezone.utc)
    d7, d30 = (agora - timedelta(days=7)).isoformat(), (agora - timedelta(days=30)).isoformat()
    alertas = [dict(zip(("quando", "loja", "nome", "url", "preco", "nivel", "nota", "motivo", "razoes", "normal",
                         "confirmado", "nota_confirmacao", "minimo_30d"), r)) for r in db.execute(
        """SELECT a.quando, p.loja, p.nome, a.url, a.preco, a.nivel, a.pontuacao, a.motivo, a.razoes, a.preco_normal,
                  a.confirmado, a.nota_confirmacao, a.minimo_30d
           FROM alertas a LEFT JOIN produtos p ON p.url=a.url WHERE a.quando>=? ORDER BY a.quando""", (d30,))]
    urls = sorted({a["url"] for a in alertas})[:400]
    hist = {u: db.execute("SELECT dia, minimo, maximo FROM precos_dia WHERE url=? ORDER BY dia", (u,)).fetchall() for u in urls}
    resumo = {
        "versao": VERSAO,
        "gerado": agora.isoformat(),
        "definicoes": {k: v for k, v in cfg.items() if k not in _PRIVADO},
        "telegram_configurado": bool(cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id")),
        "leituras_7d": [dict(zip(("categoria", "leituras", "media_produtos", "zeros", "ultimo_erro"), r)) for r in db.execute(
            """SELECT categoria, COUNT(*), ROUND(AVG(produtos),1), SUM(produtos=0), MAX(erro) FROM saude
               WHERE quando>=? GROUP BY categoria ORDER BY categoria""", (d7,))],
        "produtos_por_loja": dict(db.execute("SELECT loja, COUNT(*) FROM produtos WHERE ativo=1 GROUP BY loja").fetchall()),
        "silenciados": db.execute("SELECT COUNT(*) FROM ignorados").fetchone()[0],
        "campanhas": db.execute("SELECT loja, dia, fracao, n FROM campanhas ORDER BY dia DESC LIMIT 50").fetchall(),
        "avisos_30d": alertas,
        "historico_dos_avisados": hist,
    }
    try:
        resumo["desejos"] = (DADOS / "desejos.toml").read_text(encoding="utf-8")
    except OSError:
        pass
    texto = _TOKEN.sub("[token apagado]", json.dumps(resumo, ensure_ascii=False, indent=1, default=str))
    destino = DADOS / f"Caca-Precos-diagnostico-{datetime.now():%Y-%m-%d}.zip"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("resumo.json", texto)
        z.writestr("monitor.log", _TOKEN.sub("[token apagado]", _cauda(DADOS / "monitor.log", 6000)))
        z.writestr("app.log", _TOKEN.sub("[token apagado]", _cauda(DADOS / "app.log", 1500)))
    return str(destino)
