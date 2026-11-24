# Monitor de preços errados

Vigia produtos da **Worten**, da **Radio Popular** e (com limitações) da **Fnac**, guarda o histórico de preços e avisa por **Telegram** ou **ntfy** quando um preço parece um erro a favor do comprador.

## Como decide que um preço está "errado"

Cada leitura passa por três regras (os limites estão em `config.toml`):

| Regra | Quando dispara (padrão) | Lojas |
|---|---|---|
| Queda face ao histórico | preço ≥ 45% abaixo da mediana das últimas 10 leituras | todas |
| Desconto sobre PVPR | preço ≥ 70% abaixo do PVPR mostrado pela loja | Radio Popular |
| Diferença entre lojas | preço ≥ 50% abaixo do mesmo EAN noutra loja | Worten (e Fnac, se ler) |

Produtos cujo preço normal fica abaixo de 30 € são ignorados para cortar ruído. O mesmo produto ao mesmo preço só gera um aviso a cada 24 h.

A regra do histórico só funciona a partir da 3.ª leitura de cada produto. Por isso convém deixar o monitor correr algum tempo antes de esperar avisos.

## Instalação

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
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
# Adicionar produtos concretos
python monitor.py adicionar https://www.worten.pt/produtos/...  https://www.radiopopular.pt/produto/...
python monitor.py adicionar --ficheiro produtos.txt

# Descobrir produtos automaticamente
python monitor.py descobrir-worten iphone --max-sitemaps 40 --max 300   # palavras têm de aparecer no URL
python monitor.py descobrir-rp                                           # produtos na página inicial
python monitor.py descobrir-rp https://www.radiopopular.pt/black-friday-tvs-soundbars-e-colunas

# Verificar preços (é isto que se agenda)
python monitor.py verificar
python monitor.py listar
```

## Agendar

**No seu computador ou num Raspberry Pi (cron), de 30 em 30 minutos:**
```
*/30 * * * * cd /caminho/precos-errados && .venv/bin/python monitor.py verificar >> monitor.log 2>&1
```

**GitHub Actions**: o ficheiro `.github/workflows/verificar.yml` corre de 30 em 30 minutos e guarda `precos.db` no repositório. Crie os secrets `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` (ou `NTFY_TOPIC`). As lojas podem bloquear os IPs dos servidores do GitHub; se isso acontecer, use o cron em casa.

## Como os preços são lidos

- **Worten**: JSON-LD `Product` na página do produto (preço, EAN, disponibilidade). As listagens de categoria são carregadas por JavaScript, por isso a descoberta usa o sitemap público.
- **Radio Popular**: `itemprop="price"` e o PVPR na página do produto. A descoberta usa as ligações a `/produto/` das páginas indicadas.
- **Fnac**: responde a pedidos automáticos com uma página anti-bot. O leitor existe, mas na prática falha. Não está implementada nenhuma forma de contornar o bloqueio.

## Limites e boas práticas

- Cada pedido é uma página inteira (cerca de 1 MB). Com a pausa padrão de 4 s, 300 produtos por loja levam uns 20 minutos. Vigie categorias que lhe interessem em vez de catálogos inteiros.
- Respeite os termos de utilização das lojas e não baixe `pausa_segundos`.
- Um preço errado não garante a compra: em Portugal a loja pode, em certos casos, anular encomendas com erro manifesto de preço.
- Se uma loja mudar o site, o erro aparece como `[erro] ... não encontrei ...`. Nesse caso é preciso ajustar a função respetiva em `lojas.py`.
