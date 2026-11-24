# Monitor de preços errados

Vigia **gaming** e **Apple** na **Worten** e na **Radio Popular**, guarda o histórico de preços e avisa por **Telegram** ou **ntfy** quando um preço parece um erro a favor do comprador.

## Como funciona

1. `python monitor.py varrer` abre num browser (Playwright/Chromium) as páginas de categoria listadas em `categorias.toml` e lê o preço de cada cartão de produto. Uma só página de listagem dá dezenas de preços de uma vez.
2. Cada preço fica guardado em `precos.db` (SQLite).
3. Cada leitura passa pelas regras abaixo. Se alguma disparar, recebe um aviso.

### Quando é que um preço é "errado"

| Regra | Quando dispara (padrão) |
|---|---|
| Queda face ao histórico | preço ≥ 45% abaixo da mediana das últimas 10 leituras |
| Desconto face ao preço de referência | preço ≥ 70% abaixo do preço riscado (Worten) ou do PVPR (Radio Popular) |
| Diferença entre lojas | preço ≥ 50% abaixo do mesmo EAN noutra loja |

- Os limites mudam-se em `config.toml`.
- Produtos cujo preço normal fica abaixo de 30 € são ignorados (`preco_minimo_produto`). Baixe este valor se quiser apanhar jogos e acessórios mais baratos.
- O mesmo produto ao mesmo preço só gera um aviso a cada 24 h.
- A regra do histórico só funciona a partir da 3.ª leitura de cada produto. Por isso as primeiras varreduras servem para "aprender" os preços normais.

## Categorias incluídas

**Worten**: Apple (iPhone, iPad, Mac, Watch, AirPods), PlayStation, Nintendo Switch, Xbox, desktops gaming, portáteis gaming, monitores gaming e acessórios gaming PC.

**Radio Popular**: iPhone e Apple Watch, iPad, Mac, consolas, PlayStation, Nintendo, Xbox, desktop gaming, monitores, ratos, headsets e cadeiras gaming.

Para acrescentar uma categoria, abra-a no browser, copie o URL e junte um bloco a `categorias.toml`:

```toml
[[categoria]]
nome = "Worten - Teclados gaming"
url = "https://www.worten.pt/gaming/acessorios-gaming-pc/teclados-gaming?seller_id=worten-1"
max_paginas = 5          # opcional
filtro = "LOGITECH|RAZER" # opcional: regex sobre o nome do produto
```

Na Worten, `seller_id=worten-1` deixa só o que a própria Worten vende. Sem esse parâmetro entram os vendedores do marketplace. Também cometem erros, mas trazem muito mais ruído (capas, cabos, etc.).

## Instalação

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp config.exemplo.toml config.toml
```

Requer Python 3.11 ou superior.

### Avisos no telemóvel

**Telegram (recomendado)**
1. No Telegram, fale com `@BotFather`, envie `/newbot` e copie o token.
2. Envie uma mensagem qualquer ao seu bot novo.
3. Abra `https://api.telegram.org/bot<TOKEN>/getUpdates` e copie o `chat.id`.
4. Ponha os dois valores em `config.toml` e teste com `python monitor.py testar-aviso`.

**ntfy (alternativa sem conta)**: instale a app ntfy, subscreva um tópico com um nome difícil de adivinhar e ponha esse nome em `ntfy_topic`.

## Uso

```bash
python monitor.py varrer                 # todas as categorias
python monitor.py varrer apple           # só categorias com "apple" no nome
python monitor.py listar                 # produtos e último preço
```

Para produtos soltos fora destas categorias também pode vigiar páginas de produto individuais:

```bash
python monitor.py adicionar https://www.worten.pt/produtos/...
python monitor.py verificar
```

## Agendar

**No seu computador ou num Raspberry Pi (cron), de hora a hora:**
```
17 * * * * cd /caminho/precos-errados && .venv/bin/python monitor.py varrer >> monitor.log 2>&1
```

**GitHub Actions**: `.github/workflows/verificar.yml` corre de hora a hora e guarda `precos.db` no repositório. Crie os secrets `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` (ou `NTFY_TOPIC`). As lojas podem bloquear os IPs dos servidores do GitHub; se isso acontecer, use o cron em casa.

## Limitações

- **Fnac**: responde a pedidos automáticos com uma página anti-bot e não está incluída. Não está implementada nenhuma forma de contornar o bloqueio.
- **Comparação entre lojas**: a Radio Popular mostra o EAN na listagem, mas a Worten não. Só funciona para produtos Worten vigiados pela página de produto (`adicionar`/`verificar`).
- **Mudanças nos sites**: se uma loja mudar o site, a categoria passa a dar 0 produtos. Nesse caso é preciso ajustar `listagens.py`.
- **Erro manifesto**: um preço errado não garante a compra, porque a loja pode anular encomendas com erro manifesto de preço.
- **Pausas**: respeite os termos de utilização das lojas e não reduza as pausas entre páginas.
