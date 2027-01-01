# Caça-Preços

App para o computador que procura preços errados (a favor do comprador) e promoções fortes em **gaming**, **Apple**, **informática** e **roupa**, e avisa pelo **Telegram**. Tudo corre e fica guardado no seu computador: não precisa de GitHub nem de cloud.

Lojas: Worten, Radio Popular, Globaldata, Castro Electrónica, Auchan, Tek4life, Darty (antiga MediaMarkt), LDLC Espanha, Amazon Espanha (tecnologia e roupa), Urban Project e Tommy Hilfiger oficial. Mais uma tentativa na PCDiga, PCComponentes, Chip7 e Novo Atalho (ver Limitações).

## Instalação (Windows)

1. Descarregue **`Caca-Precos-Setup.exe`** (https://github.com/LuisFerreiraDST/precos-errados/raw/downloads/Caca-Precos-Setup.exe, ou o ficheiro que lhe mandei) e abra-o.
   O Windows pode mostrar "O Windows protegeu o PC", porque o instalador não tem assinatura paga:
   carregue em **Mais informações → Executar mesmo assim**.
2. Não é preciso instalar Python nem nada: o instalador traz tudo (cerca de 40 MB) e usa o **Edge**
   que já vem no Windows para ler as lojas. Instala só para o seu utilizador, sem pedir administrador.
3. A app abre sozinha. Vá a **Definições**, ponha o token e o chat ID do Telegram (ver abaixo) e carregue
   em **Enviar mensagem de teste**.

Ficam o atalho **Caça-Preços** no ambiente de trabalho e no menu Iniciar, e o arranque com o Windows em
segundo plano. Desinstala-se em *Definições do Windows → Aplicações*.

### Onde ficam os seus dados

O programa e os dados estão separados:

- programa: `%LOCALAPPDATA%\Programs\Caça-Preços` (substituído em cada atualização);
- **dados**: `%LOCALAPPDATA%\Caça-Preços`: definições (`config.toml`), lista de desejos (`desejos.toml`),
  histórico de preços e silenciados (`precos.db`), registos. **Nenhuma atualização nem desinstalação lhes toca.**

Se vem de uma versão antiga (pasta com `instalar.bat`), na primeira vez a app copia de lá as definições, os
desejos e o histórico para a pasta de dados. A pasta antiga pode depois ser apagada.

### Atualizar

Em **Definições → Versão e dados → Procurar atualização**. Se houver versão nova, **Instalar** descarrega o
instalador novo, confirma a impressão digital (SHA-256), fecha a app, instala e volta a abri-la. A app também
verifica sozinha de 6 em 6 horas e avisa no Início. Só lê o ficheiro `versao.json` do repositório público
do projeto; nada seu é enviado.

### Sem instalador (Python)

Quem preferir: instale o Python 3.11+ ("Add Python to PATH"), extraia o zip e corra `instalar.bat`
(Mac/Linux: `bash instalar.sh` e `.venv/bin/python app.py`). Os dados ficam na mesma pasta de dados.

### Afinar com os seus dados

Depois de uns dias de uso, em **Definições → Criar pacote de diagnóstico** é criado um zip com o registo e
as estatísticas (sem o token nem o chat do Telegram). Mande-mo e eu ajusto os limites.

### Histórico de 12 meses

As leituras completas ficam 1 ano e o resumo por dia de cada produto fica 3 anos. Também se guarda o preço dos produtos esgotados e dos tamanhos que não lhe servem (sem avisos), para o histórico ficar completo. Serve para
dizer "o preço mais baixo dos últimos 12 meses" (sobe a nota), "já esteve mais barato a 80 € em março"
(desce a nota) e "há um ano, nesta altura, esteve a X €: costuma baixar nesta época". O gráfico de cada
produto mostra o ano inteiro.

## A app

- **Início**: o estado (a procurar, com barra de progresso, ou em espera e quando é a próxima procura), os botões **Procurar eletrónica** e **Procurar roupa**, os números das últimas 24 h e as melhores oportunidades da semana.
- **Ofertas**: todos os avisos (possíveis erros, preços-alvo e promoções), com a **nota de 0 a 100** e a razão, filtros por tipo e loja, e ordenação por nota, data, desconto ou preço. Mostra quando um preço já voltou a subir.
- **Pesquisar**: procure qualquer produto em todas as lojas lidas, com o preço atual e o mais baixo dos últimos 30 dias.
- **Análise**: descontos fora do normal em todas as lojas e onde o mesmo modelo está mais barato.
- **Desejos**: a lista de desejos com o alvo de cada produto, o preço habitual e o melhor preço visto agora. Junte ou tire produtos sem abrir ficheiros.
- **Lojas**: ligue ou desligue cada loja; vê categoria a categoria se leu produtos (verde) ou deu 0 (vermelho).
- **Definições**: Telegram, de quanto em quanto tempo procura (eletrónica de hora a hora e roupa de 3 em 3 horas, por omissão), arranque com o Windows, nota mínima das promoções, género e tamanhos da roupa.
- **Registo**: o que o motor está a fazer, em direto (também em `monitor.log`).

Clicar num produto abre o **histórico de preços em gráfico**, com o preço riscado da loja e o mesmo modelo noutras lojas.

Fechar a janela não pára a app: continua a procurar em segundo plano. Para a fechar por completo: **Definições → Fechar o Caça-Preços por completo**. Para voltar a abrir, use o atalho.

### Telegram

1. No Telegram, fale com `@BotFather`, envie `/newbot` e copie o token.
2. Envie uma mensagem qualquer ao seu bot novo.
3. Abra `https://api.telegram.org/bot<TOKEN>/getUpdates` e copie o número em `"chat":{"id":...}`.
4. Cole os dois em **Definições** e carregue em **Enviar mensagem de teste**.

**Botões e comandos.** Cada aviso traz os botões 🛒 *Abrir na loja*, 🔕 *Não me interessa*
(esse produto não volta a avisar) e ⭐ *Juntar aos desejos*. No resumo de promoções há os botões
🔕 1, 🔕 2… para silenciar cada uma. Ao escrever "/" o Telegram mostra a lista de comandos:

- `/preco rtx 5070` (ou escrever só o nome, sem comando): os 10 preços mais baixos agora, em todas as lojas,
  com o mínimo dos últimos 30 dias;
- `/desejos` (melhor preço de cada desejo, os mais perto do alvo primeiro) e `/desejo 120 superlight 2` (juntar);
- `/ofertas`, `/semana`, `/estado`, `/procurar`, `/roupa`, `/parar`, `/lojas` (o que está a funcionar),
  `/silenciados` (com botões 🔔 para voltar a avisar).

Os cliques e comandos são tratados pela app no computador (tem de estar a correr) e só são aceites os que vêm
do seu chat. **Nenhum aviso se perde:** sem internet ou com o Telegram em baixo, a mensagem fica guardada e
segue assim que houver ligação, marcada com a hora original. Respeita também o limite de mensagens do Telegram.

### O que faz som

Só os possíveis erros de preço tocam no telemóvel. Desejos, promoções e resumos chegam em silêncio
(Definições → *Só os erros fazem som*). Os desejos vêm numa só mensagem por procura, com o produto mais
barato de cada um; o mesmo desejo só volta a avisar ao fim de 3 dias ou se baixar mais 3 %. As versões
"SE", "Mini" e "V2 X" não contam para um desejo que não as mencione.

## Rapidez: várias lojas ao mesmo tempo e ronda rápida

- A procura lê 3 lojas ao mesmo tempo (Definições → *Lojas ao mesmo tempo*, 1 a 6). Cada loja continua a
  receber os pedidos ao mesmo ritmo.
- Entre as procuras completas há uma **ronda rápida** de 10 em 10 minutos: promoções, outlets, gráficas,
  portáteis, Apple e PlayStation, no máximo 2 páginas por categoria. Nunca lê a Amazon nem as lojas em
  tentativa. Mudar as categorias: `categorias_quentes` (expressão regular) em config.toml.

## Comunidades de promoções

De 10 em 10 minutos a app lê os feeds RSS públicos do **Chollometro** e do **Blogdechollos** (Espanha) e avisa
quando uma publicação nova fala em erro de preço (toca), está a metade do preço normal do mesmo modelo (toca)
ou bate com um desejo ao preço-alvo (em silêncio). Apanha assim lojas que a app não consegue ler, como a
Amazon. São publicações de outras pessoas: confirme o preço, o cupão e se envia para Portugal.

## Antes de avisar: confirmação na página

Antes de mandar um aviso (todos os possíveis erros e preços-alvo e as 12 promoções com melhor nota),
a app abre a página do produto e volta a ler o preço e o stock:

- se a página mostra um preço mais alto, a listagem enganou-se e **não há aviso**;
- se está esgotado, as promoções são descartadas e os erros seguem com a indicação "esgotado";
- se a loja mostra o **"preço mais baixo dos últimos 30 dias"** (obrigatório por lei europeia quando
  anunciam um desconto), esse valor entra na nota: abaixo do mínimo de 30 dias sobe a nota; se a loja
  já teve este preço no último mês, a nota desce e um "erro" passa a promoção.

A mensagem diz "✅ confirmado na página às 14:32" ou "❔ não confirmado" (ex.: a loja bloqueou).
Pode desligar em **Definições → Confirmar na página**.

Nota sobre histórico de preços de sites como o Keepa ou o camelcamelcamel: as suas condições não
permitem a leitura automática e a API do Keepa é paga, por isso não são usados. A app usa o histórico
que ela própria guarda e o mínimo de 30 dias declarado pela loja.

## Épocas de descontos (Black Friday, saldos, Prime Day)

Nessas alturas, descontos de 50–60 % são normais e encheriam o Telegram. Uma loja passa a estar
"em campanha" quando 20 % ou mais dos seus produtos descem 15 % ou mais de uma leitura para a outra,
ou nas datas habituais (20/11–02/12, 26/12–31/01, 01/07–20/07). Durante 3 dias as promoções precisam
de mais 15 pontos de nota e um "possível erro" precisa de nota 75. O ecrã Início mostra quando isto
está ativo.

## Resumo semanal e cópias de segurança

- **Domingo a partir das 18 h**: resumo no Telegram com as maiores descidas da semana face ao mês
  anterior, as melhores notas e os desejos mais perto do alvo (ou `/semana` a qualquer momento).
- **Cópia diária** da base de dados (todo o histórico de preços), dos desejos, das categorias e das
  definições para a pasta `OneDrive\Caça-Preços (cópias)` (se tiver OneDrive) ou `copias\` na pasta
  da app. Ficam as últimas 14. As definições incluem o token do bot do Telegram: se partilhar a pasta,
  tenha isso em conta. A pasta muda-se em **Definições → Cópias de segurança**.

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

Os limites estão em `config.toml`: `pontuacao_minima_promocao`, `pontuacao_minima_erro_riscado` e `pontuacao_promocao_sem_regra`. A **Análise** e as **Ofertas** da app também mostram a nota.

### Erros de escrita ("imputação")

Os melhores erros não são descontos: são preços mal escritos por quem os pôs na loja. Cada preço é
comparado com o riscado, com o habitual do produto, com outras lojas e com o preço oficial, à procura de:

| Padrão | Exemplo |
|---|---|
| vírgula no sítio errado (÷10, ÷100) | 129,90 € em vez de 1299 € |
| algarismo a menos | 199 € em vez de 1199 € |
| primeiro algarismo trocado (preços não redondos, só contra outras lojas/histórico) | 243 € em vez de 843 € |
| preço de marcação | 1 € ou 0,01 € num monitor |
| preço sem IVA (só contra o histórico do produto) | 121,94 € = 149,99 € ÷ 1,23 |

Os quatro primeiros tocam logo como **erro** (✍️ no aviso, com a explicação). Saldos com preços
redondos (199,99 € em vez de 499,99 €) não contam como engano. Desligar: `detetar_enganos = false` em config.toml.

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

**Lojas oficiais**: Logitech G (loja espanhola, em euros: ratos, teclados, auscultadores e
recondicionados certificados) e Samsung Portugal (monitores). A Corsair bloqueia e a HyperX só vende em dólares.

**Outlet e segunda mão**: Globaldata Outlet e Amazon Segunda Mano (informática). Estes artigos nunca são
comparados com o preço de produtos novos noutras lojas, nem contam para a lista de desejos.

**Auchan**: gaming (consolas, jogos, acessórios, monitores), iPhone, iPad, portáteis gaming e MacBook, Apple Watch.

**Apple oficial (apple.com/pt)**: não é vigiada como loja; serve de preço de referência para os produtos Apple de todas as lojas. Capas, acessórios, recondicionados e Macs com chip antigo (M1–M4) não são comparados.

**Tek4life**: Apple, consolas, periféricos, monitores, portáteis e headsets gaming, placas gráficas e desktops.

**Darty** (antiga MediaMarkt Portugal): Apple (iPhone, iPad, MacBook, AirPods), PlayStation, consolas, acessórios PC gaming, ratos, teclados, headsets, monitores, portáteis e desktops gaming, cadeiras. Lida no browser (48 produtos de cada vez, com o PVPr).

**LDLC Espanha** (envia para Portugal): ratos, teclados, headsets, monitores, placas gráficas, processadores, RAM, SSD, motherboards, fontes, MacBook, PS5 e comandos.

**Amazon Espanha, tecnologia**: ratos, teclados e headsets gaming, monitores 240 Hz, placas gráficas, processadores, RAM DDR5, SSD NVMe, Apple, PlayStation e comandos. Só produtos **vendidos pela própria Amazon** (sem marketplace) e de marcas conhecidas.

**Tentativa** (PCDiga, PCComponentes, Chip7, Novo Atalho): a app abre cada uma uma vez por procura com um browser normal. Se aparecer o desafio anti-bot, a loja é saltada até à procura seguinte (não se contorna). Se abrir, os produtos são lidos de forma genérica e os avisos pedem para confirmar o preço na página.

**Excluídos**: jogos de Xbox e de Nintendo Switch (config `excluir_produtos`).

**Castro Electrónica**: consolas e mesas gaming. É sobretudo uma loja de componentes e peças.

**Moda**:
- **Urban Project**: Tommy Hilfiger, Tommy Jeans, Calvin Klein, Ralph Lauren e Lacoste. Lê cada variante (cor e tamanho) com preço, preço riscado e stock.
- **Tommy Hilfiger oficial**: saldos de homem. Para senhora, acrescente `https://pt.tommy.com/womens-sale`.
- **Amazon Espanha**: pesquisas das quatro marcas na secção de moda. É experimental (ver Limitações).

### Mais lojas (2.0.2)

- **Coolmod** (Espanha): gráficas, monitores, ratos, teclados, auscultadores, RAM e SSD.
- **Sport Zone**: sapatilhas e promoções de homem.
- **Inforpor, PCMontagens, Alientech, Redcomputer e König**: as categorias são *descobertas* a cada
  procura. A app abre a página inicial, segue primeiro os links de promoções e outlet (onde aparecem mais
  erros) e depois os de monitores, gráficas, periféricos, RAM e SSD, até 10 categorias por loja. Qualquer
  outra loja pode ser juntada assim em `categorias.toml`:
  `url = "https://loja.pt/#descobrir:promo|outlet|monitor"`.
- Lojas sem leitor próprio passam a usar o leitor genérico em vez de serem saltadas.

### Género e tamanhos

Em **Definições → Roupa** escolhe roupa de **homem, mulher ou ambos** e os tamanhos (para 1,77 m e 75 kg: M, cintura 31–32).

Na roupa só contam descontos muito grandes: possível erro a partir de 80% abaixo do preço riscado, promoção forte a partir de 70%, e lista de desejos 70% abaixo do preço habitual.

### Tamanhos

Em **Definições** (ou `tamanhos = [...]` em `config.toml`):

- **Urban Project**: só são guardadas e avisadas as variantes nesses tamanhos e com stock. Produtos sem tamanho (bonés, malas) entram sempre. Calças "30/32" contam pela cintura; sapatilhas "40 2/3" contam como 40.
- **Tommy oficial e Amazon**: a listagem não mostra tamanhos, por isso o aviso diz para confirmar.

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

## Medianas guardadas

Em cada leitura fica guardada, por dia, a mediana, o mínimo e o máximo de cada modelo (todas as lojas) e de cada desejo, durante um ano (tabela `estatisticas` na base de dados). Quando um modelo está hoje só numa loja, a regra "mesmo modelo noutras lojas" compara com a mediana guardada dos últimos 30 dias.

## Limitações

- **Fnac**: responde a pedidos automáticos com uma página anti-bot e não está incluída. Não está implementada nenhuma forma de contornar o bloqueio.
- **PCDiga, PCComponentes, Chip7 e Novo Atalho**: mostram um desafio anti-bot da Cloudflare ("Um momento…") a navegadores automáticos. A app tenta cada uma uma vez por procura, com um browser normal; se aparecer o desafio, salta a loja (veja em **Lojas**). Não se contorna o bloqueio. **Continente**: o mesmo desafio; não incluído.
- **KuantoKusta**: recusa o acesso ("Access Denied").
- **El Corte Inglés**: esconde os preços a navegadores automáticos e não está incluído.
- **Zalando**: redireciona para uma página de "browser não suportado" e não está incluída.
- **Sport Zone (Sprinter)**: tem pouquíssimos artigos destas marcas e não está incluída.
- **Amazon Espanha**: experimental. A Amazon bloqueia às vezes (erro 503). Quando há bloqueio, a categoria é saltada e aparece um aviso no registo; não se tenta contornar. Os termos de utilização da Amazon não permitem recolha automática, por isso use com moderação e por sua conta.
- **Saldos**: durante saldos fortes (ex.: Black Friday) há descontos legítimos de 60–70%. Se receber avisos a mais, suba `desconto_referencia` para 0.75 ou 0.80.
- **Comparação entre lojas**: a Radio Popular mostra o EAN na listagem, mas a Worten não. Só funciona para produtos Worten vigiados pela página de produto (`adicionar`/`verificar`).
- **Avarias**: se uma categoria der 0 produtos em duas leituras seguidas (a loja mudou o site ou está a bloquear), recebe um ⚠️ no Telegram, no máximo uma vez por dia, e a categoria fica vermelha em **Lojas**.
- **Mudanças nos sites**: se uma loja mudar o site, a categoria passa a dar 0 produtos. Nesse caso é preciso ajustar `listagens.py`.
- **Erro manifesto**: um preço errado não garante a compra, porque a loja pode anular encomendas com erro manifesto de preço.
- **Pausas**: respeite os termos de utilização das lojas e não reduza as pausas entre páginas.

## Linha de comandos (opcional)

A app usa o `monitor.py` por baixo. Também pode corrê-lo à mão:

```bash
python monitor.py varrer                 # todas as categorias
python monitor.py varrer "Darty - "      # só categorias com este texto no nome
python monitor.py listar                 # produtos e último preço
python monitor.py testar-aviso           # mensagem de teste no Telegram
python monitor.py relatorio              # relatório em HTML (relatorio.html)
```
