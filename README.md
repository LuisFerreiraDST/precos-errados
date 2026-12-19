# Monitor de preços errados

Vigia **gaming**, **Apple** e **informática** na **Worten**, na **Radio Popular**, na **Globaldata**, na **Castro Electrónica**, na **Auchan**, na **Tek4life**, na **Darty** (antiga MediaMarkt), na **LDLC Espanha** e na **Amazon Espanha**, e **roupa** (Tommy Hilfiger, Tommy Jeans, Calvin Klein, Ralph Lauren, Lacoste) na **Urban Project**, na **loja oficial da Tommy** e na **Amazon Espanha**. Guarda o histórico de preços e avisa por **Telegram** ou **ntfy** quando um preço parece um erro a favor do comprador.

## Como funciona

1. `python monitor.py varrer` abre num browser (Playwright/Chromium) as páginas de categoria listadas em `categorias.toml` e lê o preço de cada cartão de produto. Uma só página de listagem dá dezenas de preços de uma vez.
2. Cada preço fica guardado em `precos.db` (SQLite).
3. Cada leitura passa pelas regras abaixo. Se alguma disparar, recebe um aviso.

### Dois níveis de aviso

- 🚨 **Possível erro**: limites altos (tabela abaixo). Uma mensagem por produto, enviada assim que a categoria acaba de ser lida.
- 🔥 **Promoção forte**: as mesmas regras com limites mais baixos (≥50% abaixo do preço riscado, ≥30% de queda face ao histórico, ≥35% abaixo das outras versões ou de outra loja). Chegam **numa só mensagem de resumo** no fim de cada leitura, com os maiores descontos primeiro. A mesma promoção só volta a aparecer ao fim de 7 dias. Para desligar: `avisar_promocoes = false`.

### Lista de desejos (preço-alvo)

Em `desejos.toml` escreve os produtos que quer e o preço que considera excelente. Em cada leitura todas as lojas são comparadas com a lista; se algum aparecer ao preço-alvo ou abaixo, chega logo um **🎯 Preço-alvo atingido**. Exemplo:

```toml
[[desejo]]
nome = "Razer Viper V4 Pro"
procurar = "viper v4 pro"   # todas estas palavras têm de aparecer no nome
preco_maximo = 99
```

Em vez de `procurar` pode usar `padrao`, uma expressão regular sobre o nome (usada nos monitores para CS2, para filtrar tamanho e Hz). Capas, películas, cabos e recondicionados são ignorados automaticamente. O produto tem de estar numa das categorias vigiadas (`categorias.toml`).

**Alvo automático (preço médio)**: em cada leitura, o alvo de cada desejo é calculado com os preços dos últimos 30 dias de todas as lojas: tem de estar 20% abaixo do preço habitual (mediana; 50% na roupa, `desconto = 0.50`) **e** 5% abaixo do mais barato visto no mês. O `preco_maximo` só conta enquanto o produto ainda não apareceu em nenhuma leitura. Para um produto ficar sempre com o seu valor, acrescente `fixo = true`.

### Nota de 0 a 100 (promoções inteligentes)

Cada aviso traz uma **nota** que junta todas as provas num "preço justo" ponderado:
- o histórico do próprio produto (vale mais quanto mais leituras tiver);
- o mesmo modelo noutras lojas e o mesmo EAN noutra loja;
- o preço oficial da Apple;
- as outras versões do mesmo produto (valem pouco);
- o preço riscado / PVPr da loja, que vale pouco, porque muitas vezes é inventado. Se o histórico mostra que o produto já se vendeu perto desse preço, o desconto é real e o riscado passa a valer muito. Se nunca lá esteve, é marcado como **falso desconto** e a nota desce.

A nota sobe com o desconto face ao preço justo, quando várias fontes concordam, quando é o **mínimo de sempre**, quando é a loja mais barata e com a poupança em euros. O resumo de promoções vem **ordenado pela nota**, com a razão principal de cada uma.

Regras práticas:
- uma promoção com nota abaixo de 35 não entra no resumo;
- um "erro" que só se apoia no preço riscado, sem histórico nem outra loja a confirmar, desce a promoção (exceto a partir de -85%);
- uma nota de 70 ou mais entra no resumo mesmo que nenhuma regra isolada tenha disparado.

Os limites estão em `config.toml`: `pontuacao_minima_promocao`, `pontuacao_minima_erro_riscado` e `pontuacao_promocao_sem_regra`. O relatório também mostra a nota de cada desconto.

### Preço estável e avisos repetidos

- Se o produto já esteve a este preço (ou abaixo) nas últimas 3 leituras, **não há aviso**, mesmo com um preço riscado muito mais alto: é um desconto permanente, não um erro. Só uma descida nova conta.
- O mesmo produto ao mesmo preço só avisa **uma vez em 30 dias** (`horas_entre_alertas_repetidos = 720`).

### Quando é que um preço é "errado"

| Regra | Quando dispara (padrão) |
|---|---|
| Queda face ao histórico | preço ≥ 45% abaixo da mediana das últimas 10 leituras |
| Desconto face ao preço de referência | preço ≥ 65% abaixo do preço riscado (Worten) ou do PVPR (Radio Popular) |
| Diferença entre lojas | preço ≥ 50% abaixo do mesmo EAN noutra loja |
| Preço oficial Apple | iPhone/iPad/Mac/Watch ≥ 45% abaixo do preço "desde" desse modelo na apple.com/pt (qualquer loja, 1.ª leitura) |
| Mesmo modelo noutras lojas | consolas, placas gráficas, processadores e Apple (modelo + capacidade) ≥ 45% abaixo da mediana de pelo menos 2 outras lojas |
| Versões do mesmo produto | preço ≥ 50% abaixo das outras cores/tamanhos/versões do mesmo produto, na mesma loja e na mesma leitura |

- Os limites mudam-se em `config.toml`.
- Produtos cujo preço normal fica abaixo de 30 € são ignorados (`preco_minimo_produto`). Baixe este valor se quiser apanhar jogos e acessórios mais baratos.
- O mesmo produto ao mesmo preço só gera um aviso a cada 24 h.
- Funcionam logo na 1.ª leitura: o desconto face ao preço riscado e a comparação com as outras versões do mesmo produto (ex.: iPhone prateado a 1300 € e azul a 130 €). A queda face ao histórico funciona a partir da 2.ª leitura.

## Categorias incluídas

**Worten**: Apple (iPhone, iPad, Mac, Watch, AirPods), PlayStation, Nintendo Switch, Xbox, desktops gaming, portáteis gaming, monitores gaming e acessórios gaming PC.

**Radio Popular**: iPhone e Apple Watch, iPad, Mac, consolas, PlayStation, Nintendo, Xbox, desktop gaming, monitores, ratos, headsets e cadeiras gaming.

**Globaldata**: placas gráficas, processadores, SSD, memórias RAM, motherboards, fontes, caixas, refrigeração, portáteis, Apple, consolas, monitores, ratos, teclados, gamepads e headsets.

**Auchan**: gaming (consolas, jogos, acessórios, monitores), iPhone, iPad, portáteis gaming e MacBook, Apple Watch.

**Apple oficial (apple.com/pt)**: não é vigiada como loja; serve de preço de referência para os produtos Apple de todas as lojas. Capas, acessórios, recondicionados e Macs com chip antigo (M1–M4) não são comparados.

**Tek4life**: Apple, consolas, periféricos, monitores, portáteis e headsets gaming, placas gráficas e desktops.

**Darty** (antiga MediaMarkt Portugal): Apple (iPhone, iPad, MacBook, AirPods), PlayStation, consolas, acessórios PC gaming, ratos, teclados, headsets, monitores, portáteis e desktops gaming, cadeiras. Lida no browser (48 produtos de cada vez, com o PVPr).

**LDLC Espanha** (envia para Portugal): ratos, teclados, headsets, monitores, placas gráficas, processadores, RAM, SSD, motherboards, fontes, MacBook, PS5 e comandos.

**Amazon Espanha, tecnologia**: ratos, teclados e headsets gaming, monitores 240 Hz, placas gráficas, processadores, RAM DDR5, SSD NVMe, Apple, PlayStation e comandos. Só produtos **vendidos pela própria Amazon** (sem marketplace) e de marcas conhecidas. Corre no computador de casa (a Amazon bloqueia a cloud).

**Tentativa a partir de casa** (PCDiga, PCComponentes, Chip7, Novo Atalho): estas lojas mostram um desafio anti-bot à cloud. O computador de casa abre cada uma uma vez com um browser normal. Se aparecer o desafio, a loja é saltada até à leitura seguinte e fica escrito no registo (`monitor.log`); não se contorna. Se abrir, os produtos são lidos de forma genérica e os avisos pedem para confirmar o preço na página. As que funcionarem aparecem também na contagem por loja do relatório.

**Excluídos**: jogos de Xbox e de Nintendo Switch (config `excluir_produtos`).

**Castro Electrónica**: consolas e mesas gaming. É sobretudo uma loja de componentes e peças.

**Moda**:
- **Urban Project**: Tommy Hilfiger, Tommy Jeans, Calvin Klein, Ralph Lauren e Lacoste. Lê cada variante (cor e tamanho) com preço, preço riscado e stock.
- **Tommy Hilfiger oficial**: saldos de homem. Para senhora, acrescente `https://pt.tommy.com/womens-sale`.
- **Amazon Espanha**: pesquisas das quatro marcas na secção de moda. É experimental (ver Limitações).

### Género e tamanhos (`configurar.bat`)

Faça duplo clique em `configurar.bat` (ou `python monitor.py configurar`): pergunta se quer roupa de **homem, mulher ou ambos**, a altura e o peso (sugere tamanhos) e os tamanhos de calçado, e grava tudo em `config.toml`. No GitHub, mude `genero` e `tamanhos` em `config.exemplo.toml`.

Na roupa só contam descontos muito grandes: possível erro a partir de 80% abaixo do preço riscado, promoção forte a partir de 70%, e lista de desejos 70% abaixo do preço habitual.

### Tamanhos

Em `config.toml`:

```toml
tamanhos = ["M", "L", "30", "32", "40", "41"]
```

- **Urban Project**: só são guardadas e avisadas as variantes nesses tamanhos e com stock. Produtos sem tamanho (bonés, malas) entram sempre. Calças "30/32" contam pela cintura; sapatilhas "40 2/3" contam como 40.
- **Tommy oficial e Amazon**: a listagem não mostra tamanhos, por isso o aviso diz para confirmar.

Para correr só a moda ou só a eletrónica:

```bash
python monitor.py varrer moda
python monitor.py varrer worten "radio popular" globaldata castro auchan
```

Para acrescentar uma categoria, abra-a no browser, copie o URL e junte um bloco a `categorias.toml`:

```toml
[[categoria]]
nome = "Worten - Teclados gaming"
url = "https://www.worten.pt/gaming/acessorios-gaming-pc/teclados-gaming?seller_id=worten-1"
max_paginas = 5          # opcional
filtro = "LOGITECH|RAZER" # opcional: regex sobre o nome do produto
preco_minimo = 20         # opcional: substitui preco_minimo_produto nesta categoria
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

## Relatório de preços de tecnologia (`relatorio.bat`)

Faça duplo clique em `relatorio.bat`:
- **1)** faz uma leitura nova de todas as lojas e categorias de tecnologia (`categorias_analise.toml`: gaming, componentes, Apple, TVs, smartphones, portáteis, tablets, áudio, smartwatches; cerca de 1h15) e abre o relatório no browser;
- **2)** abre o relatório com a última leitura.

O relatório mostra os descontos fora do normal (mesmo modelo noutras lojas, preço riscado, outras versões, preço oficial Apple) e onde o mesmo produto está mais barato. Usa uma base de dados própria (`analise.db`) e não envia avisos.

## Computador e cloud a trabalhar em conjunto

O computador de casa lê as lojas que bloqueiam a cloud (Worten, Tommy oficial, Amazon). No fim de cada leitura envia os preços e os avisos já enviados para o ramo `dados` do repositório (ficheiro `casa.json`, substituído de cada vez). O GitHub Actions e o relatório diário vão buscar esse ficheiro antes de analisar: a comparação entre lojas, as medianas e o relatório passam a incluir as lojas de casa, e os avisos não se repetem. Com o computador desligado, tudo continua só com as lojas da cloud.

Para o computador poder enviar, crie uma chave do GitHub (uma vez):
1. Abra github.com/settings/personal-access-tokens/new (Fine-grained token).
2. Nome: `precos-errados`; Expiration: 1 ano; Repository access: **Only select repositories** → `precos-errados`.
3. Permissions → Repository permissions → **Contents: Read and write**. Carregue em **Generate token** e copie-o.
4. Corra `configurar.bat` e cole a chave quando pedir (ou escreva `github_token = "..."` em `config.toml`).

## Medianas guardadas

Em cada leitura fica guardada, por dia, a mediana, o mínimo e o máximo de cada modelo (todas as lojas) e de cada desejo, durante um ano (tabela `estatisticas` na base de dados). Quando um modelo está hoje só numa loja, a regra "mesmo modelo noutras lojas" compara com a mediana guardada dos últimos 30 dias.

## Agendar

**No seu computador ou num Raspberry Pi (cron):** eletrónica de hora a hora (cerca de 15 min) e moda de 3 em 3 horas (cerca de 45 min).
```
17 * * * *   cd /caminho/precos-errados && .venv/bin/python monitor.py varrer worten "radio popular" globaldata castro auchan >> monitor.log 2>&1
41 */3 * * * cd /caminho/precos-errados && .venv/bin/python monitor.py varrer moda >> monitor.log 2>&1
```

**GitHub Actions (sem computador ligado)**: `.github/workflows/verificar.yml` corre na cloud do GitHub, grátis num repositório público. Como o GitHub atrasa ou salta agendamentos em horas de muita carga, cada execução fica ligada ~5h30 e verifica a eletrónica de hora a hora e a Urban Project de 3 em 3 horas; um agendamento de 2 em 2 horas só serve para arrancar a execução seguinte. O GitHub desliga os agendamentos de repositórios sem atividade há 60 dias: se isso acontecer, volte a ativá-los em *Actions*.
1. Em *Settings → Secrets and variables → Actions → New repository secret*, crie `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`.
2. Em *Actions*, ative os workflows e carregue em *Run workflow* para testar.

Os limites e tamanhos vêm de `config.exemplo.toml`; o token nunca fica no código. O histórico de preços é guardado na cache do GitHub.

**Onde corre**: os dois em conjunto.
- **Computador de casa (quando ligado)**: todas as lojas — Worten, Radio Popular, Globaldata, Castro, Auchan, Tek4life, Darty, LDLC, toda a moda, Tommy oficial e Amazon (roupa e tecnologia) (`agendar.bat`).
- **GitHub (24 h por dia)**: as lojas que não bloqueiam a cloud (Radio Popular, Globaldata, Castro, Auchan, Tek4life, Darty, LDLC, Urban Project).
- Cada lado envia os seus preços e avisos para o ramo `dados` (`casa.json` / `nuvem.json`) e junta os do outro antes de cada leitura: os avisos não se repetem e a comparação entre lojas usa tudo.

## Limitações

- **Fnac**: responde a pedidos automáticos com uma página anti-bot e não está incluída. Não está implementada nenhuma forma de contornar o bloqueio.
- **PCDiga e PCComponentes**: mostram sempre o desafio anti-bot da Cloudflare ("Um momento…") e não estão incluídas.
- **Novo Atalho, Chip7 e Continente**: desafio anti-bot da Cloudflare; não incluídas.
- **KuantoKusta**: recusa o acesso ("Access Denied").
- **Darty Portugal (antigo MediaMarkt)**: as páginas de coleção não mostram produtos quando abertas de forma automática.
- **El Corte Inglés**: esconde os preços a navegadores automáticos e não está incluído.
- **Zalando**: redireciona para uma página de "browser não suportado" e não está incluída.
- **Sport Zone (Sprinter)**: tem pouquíssimos artigos destas marcas e não está incluída.
- **Amazon Espanha**: experimental. A partir de servidores (GitHub Actions, cloud) a Amazon responde quase sempre com erro 503. A partir de casa costuma funcionar melhor. Quando há bloqueio, a categoria é saltada e aparece um aviso no registo; não se tenta contornar. Os termos de utilização da Amazon não permitem recolha automática, por isso use com moderação e por sua conta.
- **Saldos**: durante saldos fortes (ex.: Black Friday) há descontos legítimos de 60–70%. Se receber avisos a mais, suba `desconto_referencia` para 0.75 ou 0.80.
- **Comparação entre lojas**: a Radio Popular mostra o EAN na listagem, mas a Worten não. Só funciona para produtos Worten vigiados pela página de produto (`adicionar`/`verificar`).
- **Avarias**: se uma categoria der 0 produtos em duas leituras seguidas (a loja mudou o site ou está a bloquear), recebe um ⚠️ no Telegram, no máximo uma vez por dia.
- **Mudanças nos sites**: se uma loja mudar o site, a categoria passa a dar 0 produtos. Nesse caso é preciso ajustar `listagens.py`.
- **Erro manifesto**: um preço errado não garante a compra, porque a loja pode anular encomendas com erro manifesto de preço.
- **Pausas**: respeite os termos de utilização das lojas e não reduza as pausas entre páginas.
