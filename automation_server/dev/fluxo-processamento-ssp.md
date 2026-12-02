# Como o Diário Oficial vira o boletim da SSP-SP

O filtro de **palavras-chave + regex** continua sendo a porta de entrada. Ele seleciona publicações inteiras pelo texto **e pela hierarquia do Diário Oficial**. O Gemini recebe essas publicações em grupos, lê o contexto e devolve uma decisão editorial por publicação, com referências à fonte. O Python confere as decisões, reúne fatos relacionados, ordena as pautas e monta o e-mail.

Este documento acompanha o caminho do botão do painel na versão publicada em [`main`, commit `2b0f3bd`](https://github.com/Quanticoi/server-automacao/commit/2b0f3bdf6240705c8f23f8d8d193180301808583). Nos diagramas, **ato** é uma publicação extraída do PDF, **candidato** é um ato que passou pelo filtro e **pauta** é um item do boletim. Um ato pode trazer dois fatos independentes. Vários atos também podem compor uma única pauta.

## 1. Do clique ao e-mail

```mermaid
flowchart TD
    A["Operador clica em executar SSP-SP"] --> B["Painel recebe POST /runs/execute com job_id ssp_sp"]
    B --> C{"O job já está em execução?"}
    C -->|Sim| X["Painel responde HTTP 409"]
    C -->|Não| D["Runner registra a execução e inicia uma thread"]
    D --> E["Painel abre o detalhe da execução"]
    D --> F["Runner inicia exec_diario_ssp.py em um subprocesso Python"]
    F --> G["Consulta a edição do dia em São Paulo e coleta os PDFs"]
    G --> H["Extrai os atos dos cadernos-alvo e aplica as palavras-chave"]
    H --> I{"Há candidatos?"}
    I -->|Não| J["Encerra antes de chamar o Gemini ou abrir o SMTP"]
    I -->|Sim| K["Gemini lê os contextos e propõe decisões"]
    K --> L["Python valida cada decisão e pede reparo das pendências"]
    L --> M{"A edição tem uma decisão válida para cada candidato?"}
    M -->|Não| N["Registra a falha editorial e encerra com código 1"]
    M -->|Sim| O["Python consolida pautas, confere cobertura e renderiza texto e HTML"]
    O --> P["Grava o arquivo EML e envia via SMTP"]
    N --> R["Runner registra saída, código de término e status de e-mail"]
    J --> R
    P --> R
```

O painel devolve o identificador da execução enquanto o script continua no servidor. Há dois níveis de concorrência aqui. O runner usa uma thread para disparar o subprocesso, e o próprio módulo SSP usa até quatro threads para avaliar contextos no Gemini. O clique segue esse caminho diretamente, sem passar por Celery. [Rota do painel](../app.py) · [Runner](../core/runner.py) · [Entrada do SSP](../automations/ssp_sp/exec_diario_ssp.py)

## 2. Quais cadernos estão no escopo da SSP?

A regra de escopo é preservar as fontes que a rotina da própria SSP usava antes da revisão editorial. A primeira versão localizada no Git é a de 21/10/2026 (`c271a30`). O workflow SSP define o diretório `automation_server/automations/ssp_sp` e executa `exec_diario_ssp.py`. Nesse script, `target_suffixes` já selecionava os quatro nomes da tabela abaixo. A versão imediatamente anterior à revisão editorial (`ffbd035`) conserva a mesma lista. Uma eventual configuração operacional anterior com um único caderno precisa ser identificada para justificar uma restrição de cobertura. [Workflow original da SSP](https://github.com/Quanticoi/server-automacao/blob/c271a30/.github/workflows/ssp_sp.yml) · [Seleção original da SSP](https://github.com/Quanticoi/server-automacao/blob/c271a30/automation_server/automations/ssp_sp/exec_diario_ssp.py#L234-L241)

A busca diária usa a edição corrente do Diário Oficial do Estado de São Paulo, pela data de São Paulo. Os filtros existentes selecionam, dentro dos cadernos de origem, tanto atos da SSP e das forças policiais quanto atos de outros órgãos relacionados à segurança pública paulista. A editoria **Outros órgãos e poderes** organiza esses achados. Os exemplos editoriais de 18/11 não definem fontes de captura. Consultas separadas ao Diário da Justiça, ao Diário Oficial da União e a diários municipais, assim como o reprocessamento de edições anteriores, ficam fora da busca diária.

O ajuste editorial começa com os atos que passaram pelos filtros da edição. A IA recebe os trechos desses atos para avaliar relevância e apontar evidências. O código reúne as publicações sobre a mesma pauta e monta os destaques, as editorias e os links para a origem.

A especificação original registra essa cobertura no diagnóstico do código e pede preservar a lista. A complementar mantém as fontes e os filtros de captura. A revisão v2 concentra as mudanças na seleção e na consolidação das pautas e deixa a coleta fora das alterações autorizadas. [Escopo original, seções 1 e 3](./espec-ssp.md) · [Complementar, seção 1](./spec-complementar-ssp.md) · [Consolidação v2, seção 1](./spec-ssp-consolidacao-editorial-v2.md)

**De onde vêm os oito PDFs do log?** A coleta já funcionava assim antes da revisão editorial. Para uma única data em `America/Sao_Paulo`, o script lista os diários e suas seções, resolve as URLs disponíveis e baixa ou reutiliza cada PDF. Depois aplica a lista de quatro nomes-alvo à extração. A quantidade coletada depende das URLs disponíveis naquela data. Oito foi o total observado em 19/11/2026, não uma quantidade exigida do boletim. [Coletor anterior à revisão](https://github.com/Quanticoi/server-automacao/blob/ffbd035/automation_server/automations/ssp_sp/exec_diario_ssp.py) · [Coletor na versão documentada](https://github.com/Quanticoi/server-automacao/blob/2b0f3bd/automation_server/automations/ssp_sp/exec_diario_ssp.py#L260-L299)

| Diário listado pelo DOE em 19/11/2026 | Cadernos usados para extrair atos e selecionar candidatos | Outros PDFs conferidos no cache nessa execução |
|---|---|---|
| Executivo | Atos Normativos, Atos de Pessoal, Atos de Gestão e Despesas | Nenhum |
| Legislativo | Atos Legislativos e Parlamentares da Assembleia | Atos Administrativos da Assembleia |
| Municípios | Nenhum | Atos Municipais |
| Empresarial | Nenhum | Atos Empresariais, Atos da Jucesp |
| **Total** | **4 PDFs alimentaram a extração** | **4 PDFs ficaram apenas na coleta** |

Na execução das 09h30 de 19/11, **“PDF reutilizado”** indica que o arquivo local correspondeu à URL da edição consultada e passou nas verificações de cache. Os oito PDFs passaram nessa verificação. Os 466 candidatos vieram exclusivamente dos quatro cadernos da segunda coluna. O Tribunal de Contas apareceu na listagem do Legislativo, mas a consulta retornou HTTP 404. Como essa seção fica fora dos alvos, o coletor seguiu e ela não compõe os oito PDFs.

Há uma consequência operacional dessa ordem. Se uma seção fora do alvo **tem URL** e o download esgota as tentativas, a coleta falha antes de chegar ao filtro dos quatro cadernos. Em 19/11 a coleta terminou e a falha registrada ocorreu depois, na validação editorial.

```mermaid
flowchart TD
    A["Data da edição"] --> B["API do DOE lista diários e seções"]
    B --> C["Consulta a URL de cada seção para essa data"]
    C --> D{"Resultado da consulta"}
    D -->|URL disponível| E["Enfileira localmente o par URL e nome do arquivo"]
    D -->|404 ou URL ausente fora do alvo| F["Registra a ausência e continua a coleta"]
    D -->|404 ou URL ausente em seção-alvo consultada| X["Encerra a coleta com falha"]
    E --> G["Percorre os PDFs em série"]
    G --> H{"Cache válido da mesma edição?"}
    H -->|Sim| I["Reutiliza o PDF conferido"]
    H -->|Não| J["Baixa para arquivo temporário e verifica tamanho e integridade"]
    J -->|Válido| I
    J -->|Falhou| K["Até duas tentativas por arquivo na rodada"]
    K -->|Ainda pendente| L["Repete só os pendentes em até três rodadas"]
    L -->|Esgotou| X
    L -->|Recuperado| I
    I --> M["Com todos os downloads resolvidos, seleciona os nomes-alvo presentes"]
    M --> N["Executivo · Atos Normativos, Atos de Pessoal, Atos de Gestão e Despesas"]
    M --> O["Legislativo · Atos Legislativos e Parlamentares da Assembleia"]
    N --> P["Extrator de atos"]
    O --> P
```

O cache exige URL oficial identificada por edição, manifesto com menos de uma hora, tamanho e SHA-256 correspondentes e PDF íntegro. Cada nova tentativa de transferência começa do zero. Entre rodadas, a espera é de 30 e depois 60 segundos. O cache reaproveita **arquivos**. Ao repetir o job, extração, filtro e análise editorial rodam novamente. [Coleta e seleção dos cadernos](../automations/ssp_sp/exec_diario_ssp.py) · [Download e cache](../automations/ssp_sp/downloads.py)

## 3. Como as palavras-chave escolhem o que o Gemini vai ler

```mermaid
flowchart TD
    A["PDF de um caderno-alvo"] --> B["PyMuPDF lê da segunda página física em diante"]
    B --> C["Lê texto, fonte, tamanho e linhas separadoras"]
    C --> D["Reconstrói órgão, setor, título da decisão e corpo"]
    D --> E["Uma linha por ato com páginas inicial e final associadas em memória"]
    E --> F["Concatena os cadernos e grava diario_oficial_consolidado.csv"]
    F --> G["Para cada ato, reúne hierarquia, título e texto"]
    R["regras_ssp.csv contém Termo, Forca e Categoria"] --> H
    G --> H["Normaliza texto e termos e busca expressões inteiras por regex"]
    H --> I{"Algum termo encontrado tem força de pelo menos 3?"}
    I -->|Não| J["Ato fica fora da análise do Gemini"]
    I -->|Sim| K["Registra candidato com texto integral e proveniência"]
    K --> L["Gera ID SHA-256 com edição, caderno, URL, páginas, cabeçalho e texto"]
    L --> M["Guarda candidatos.json e prepara os contextos"]
```

| Pergunta | Comportamento do código |
|---|---|
| Onde começa e termina um ato? | O extrator reconhece órgão e setor pela fonte em negrito, em torno de 14 e 12 pontos, e título pela fonte seminegrito, em torno de 10 pontos. A tolerância é de meio ponto. Ele acumula o corpo sob o título corrente e fecha o ato nas transições de cabeçalho ou título. |
| Em quais campos se busca o termo? | Órgão, setor, área, título e texto. O extrator atual deixa a área vazia. O campo `Texto` gravado no CSV já contém o título seguido do corpo. |
| Posso escrever uma regex na coluna `Termo`? | O código trata cada termo como expressão **literal**. Normaliza acentos, caixa, pontuação e espaços, aplica `re.escape` e exige limites de palavra nas extremidades. O termo “PM” encontra a sigla isolada. |
| Vários termos fracos somam pontos? | A condição é `any(Forca >= 3)` entre as correspondências. “PM” e “Companhia” têm força 1 cada. Já “Polícia Militar” tem força 3 e basta para passar, inclusive quando aparece só no cabeçalho. |
| Quem define a editoria? | O filtro registra os termos encontrados e a categoria do primeiro termo forte. A análise editorial e as regras da edição definem a seção publicada. |
| O que ocorre se dois atos têm o mesmo texto? | A lista entregue à IA usa o ID com proveniência. Textos iguais em páginas ou cadernos diferentes podem seguir como candidatos distintos. Existe também uma tabela deduplicada por texto usada na mensagem de contagem anterior à IA. A contagem efetiva de entrada está em `candidatos.json`. |

[Extrator e registro das linhas aprovadas](../automations/ssp_sp/exec_diario_ssp.py) · [Filtro por regex](../automations/ssp_sp/regras_negocio.py) · [Vocabulário e forças](../automations/ssp_sp/regras_ssp.csv) · [Identidade e proveniência](../automations/ssp_sp/relatorio_ssp.py)

## 4. O que significa “bloco com contexto” nesta versão

Há três unidades diferentes no log. **Publicação** é o ato completo. **Trecho** é uma parte numerada desse ato que o modelo pode citar como prova. **Contexto** é o conjunto de publicações enviado em uma chamada editorial. A palavra-chave abre a porta para o ato inteiro, inclusive o texto distante da ocorrência.

```mermaid
flowchart TD
    A["Candidatos ordenados pelo ID"] --> B["Atribui uma ref de publicação a cada candidato"]
    B --> C["Em cada publicação, trecho 0 guarda o cabeçalho"]
    C --> D["Trechos 1 em diante guardam o corpo integral em partes de até 600 caracteres"]
    D --> E{"O grupo tem mais de 25 publicações?"}
    E -->|Sim| F["Divide o grupo ao meio"]
    F --> E
    E -->|Não| G["Mede os tokens do prompt completo"]
    G --> H{"Cabe em 200 mil tokens?"}
    H -->|Não, com vários atos| F
    H -->|Não, com um ato| I["Analisa todos os segmentos do ato excepcional"]
    I --> J["Recupera trechos literais selecionados e mede o contexto reduzido"]
    J -->|Ainda excede| X["Encerra com erro de contexto"]
    H -->|Sim| K["Contexto pronto"]
    J -->|Cabe| K
    K --> L["Executa até quatro contextos em paralelo"]
    L --> M["Gemini recebe instruções editoriais, parâmetros e publicações com refs"]
    M --> N["Devolve JSON com notícias, processuais e excluídos"]
```

O prompt ativo é `prompt_analise_unica.txt`. Para cada publicação ele leva órgão, setor, título, trechos numerados, estágios permitidos e um indicador de admissibilidade de movimentação processual. O modelo é `gemini-2.5-flash`. A divisão sucessiva ao meio explica como 498 candidatos podem produzir **32 contextos de 15 ou 16 atos**. O limite de 25 é um teto. O parâmetro `max_candidatos_lote: 12` presente no JSON de configuração pertence a outra rotina de lotes.

Por exemplo, **publicação 381, trechos 1 a 2** identifica a publicação dentro da execução e uma faixa dentro dela. Os trechos voltam a ser numerados a cada ato. Se o modelo responder com “160 a 259” para um ato que só possui trechos 0, 1 e 2, o Python rejeita a faixa. Esses índices apontam para trechos, e o código local recupera as posições reais no texto. [Montagem dos contextos e esquema da resposta](../automations/ssp_sp/analise_unica.py) · [Prompt ativo](../automations/ssp_sp/prompt_analise_unica.txt) · [Mapa de evidências](../automations/ssp_sp/selecao_editorial.py)

## 5. Quem decide se um fato pode ser publicado

```mermaid
flowchart TD
    A["Lê a resposta do contexto e associa decisões às refs esperadas"] --> B{"Qual decisão o modelo propôs?"}
    B -->|Notícia| C["Lê resumo, editoria, motivo, faixa de evidência e avaliação"]
    B -->|Processual| D["Lê corporação, tipo e número de processo quando informado"]
    B -->|Exclusão| E["Registra refs explícitas e motivo editorial"]
    C --> F["Reconstrói prova literal e valida números, datas, vínculo e estágio"]
    C --> G["Cada fato adicional do mesmo ato precisa de faixa própria e distinta"]
    G --> F
    D --> H["Confere vínculo policial e prova do tipo proposto na publicação"]
    F --> V{"A decisão está válida?"}
    H --> V
    E --> V
    A -->|Ref ausente ou conflito sem solução| P["Marca a referência pendente"]
    V -->|Sim| S["Preserva decisão aprovada nesta execução"]
    V -->|Não| P
    P --> R["Reparo individual com a publicação, diagnóstico e proposta anterior quando disponível"]
    R -->|Válido| S
    R -->|Ainda inválido| Q{"Ato com vários trechos e erro elegível para revisão por fato?"}
    Q -->|Não| X["Análise editorial incompleta, com ref e motivo no log"]
    Q -->|Sim| J["Gemini lê o ato inteiro e indica faixas de fatos ou propõe exclusão motivada"]
    J -->|Exclusão explícita válida| S
    J -->|Mais fatos| J1["Próxima página começa após a última faixa aceita, com o ato inteiro como contexto"]
    J1 --> J
    J -->|Fatos| F1["Python localiza as faixas na fonte e confere os limites e as sobreposições"]
    F1 --> F2["Gemini avalia cada fato com seu cabeçalho e o trecho delimitado"]
    F2 --> F3["Python valida a decisão e confere a citação no ato original"]
    F3 -->|Todos válidos| F4["Reúne as decisões sob o mesmo ID de origem"]
    F4 --> S
    F1 -->|Faixas inválidas| X
    F3 -->|Erro persiste após reparo| X
    S --> T{"Todas as publicações têm decisão válida?"}
    T -->|Sim| U["Consolida a edição em Python"]
    T -->|Persistem erros ao final| X
```

Na revisão por fato, cada resposta indica até oito faixas em ordem de leitura. O Gemini pode pedir outra página até concluir a publicação. Se o provedor devolver `MAX_TOKENS`, o sistema descarta a resposta interrompida e pede uma faixa por vez a partir da última página válida. O ato inteiro continua disponível em cada chamada. Uma segunda interrupção no formato de uma faixa é registrada como falha e impede o envio daquela edição.

**Por que uma data bloqueia um boletim do próprio dia?** A data da edição escolhe o PDF e aparece no assunto do e-mail. Uma data escrita no *resumo* pode ser a data de uma audiência, de uma nomeação ou de um prazo. O validador confere esse dado no cabeçalho e na evidência escolhida, com equivalências previstas para formatos de data e espaços de extração. Um ato publicado hoje pode mencionar um evento de outro mês. O reparo pode corrigir a faixa citada ou omitir um detalhe secundário que a fonte não sustenta.

**Por que o processo pode demorar mesmo com os arquivos em cache?** O programa conta os tokens, aguarda as respostas dos contextos e pede reparo individual das publicações pendentes. Dentro do mesmo contexto, esses reparos ocorrem em sequência. Quando um ato reúne assuntos diferentes e a resposta continua ambígua sobre o vínculo, os números, a evidência de cada fato ou a decisão de incluir, a revisão por fato pode exigir outras chamadas. Uma resolução, por exemplo, pode reunir o ingresso de policiais e licenças individuais. O sistema pode publicar o ingresso e registrar a exclusão das licenças sob a mesma origem. Uma falha transitória de transporte também pode gerar até três tentativas da mesma chamada. As aprovações ficam em memória durante a execução. A auditoria grava as evidências para consulta, mas uma nova execução começa uma nova análise.

Na execução das **23h17 de 18/11/2026** enviada no histórico, os oito PDFs vieram do cache e a extração dos quatro cadernos levou cerca de 25 segundos. As 71 chamadas de geração correspondem a 32 contextos iniciais e 39 reparos individuais. A execução terminou em cerca de 3min26s, antes do SMTP. Restaram três pendências distintas — número sem evidência na ref 134, decisão ausente ou duplicada na 199 e faixa fora dos limites na 381. Esse é um exemplo histórico de leitura do log. [Validação factual](../automations/ssp_sp/relatorio_ssp.py) · [Reparo por referência](../automations/ssp_sp/analise_unica.py) · [Chamada ao Gemini](../automations/ssp_sp/gemini_ssp.py)

## 6. Como atos aprovados viram pautas do e-mail

```mermaid
flowchart TD
    A["Edição com cobertura validada"] --> B["Expande fatos adicionais e mantém o ID do ato de origem"]
    B --> C["Aplica regras da edição, exclui rotinas e ajusta a editoria pelo destinatário da ação"]
    C --> D["Agrupa notícias por chaves específicas e reúne fontes e IDs dos membros"]
    D --> E["Ordena por prioridade operacional, classe, alcance, efeito, urgência e ID"]
    E --> F{"Qual o destino editorial?"}
    F -->|Destaque com vaga| G["Destaques do dia, até 3"]
    F -->|Sensível com prova e vaga| H["Pontos sensíveis, até 3"]
    F -->|Demais pautas| I["Distribui pelas editorias e trata os processuais"]
    I --> J["Agrega processuais por tipo e corporação ou vincula à pauta do processo já individualizado"]
    G --> K["Confere se cada fato incluído ocupa uma única posição"]
    H --> K
    J --> K
    I -->|Notícia de editoria| K
    K -->|Falha| X["Registra erro e interrompe o envio"]
    K -->|Cobertura válida| L["Gera boletim.json com seções e rastreio"]
    L --> M["Renderiza texto simples e HTML a partir do mesmo boletim"]
    M --> N["Grava boletim.eml e envia via Gmail SMTP com STARTTLS"]
```

Três exemplos mostram a diferença entre passar pelo filtro e ocupar espaço no e-mail.

| Situação | Caminho editorial |
|---|---|
| Uma designação de fiscal menciona “Polícia Militar” | A correspondência forte leva o ato ao Gemini. A regra local pode excluí-lo como rotina quando a evidência não demonstra uma exceção concreta. |
| Duas publicações anunciam a mesma oferta de curso | Quando a fonte identifica setor, curso, turma, estágio e edição compatíveis, o Python pode publicar uma pauta com as fontes dos dois atos. |
| Várias movimentações disciplinares da mesma corporação | O agrupamento distingue movimentação, absolvição e expulsão. Para movimentações com processos identificados, conta processos distintos. Se faltar identificação, conta publicações e indica essa unidade no resumo. Expulsões contam atos publicados. |

As seis editorias são Governador e Casa Civil, SSP – Gabinete, Polícia Civil, Polícia Militar, Polícia Técnico-Científica e Bombeiros, e Outros órgãos e poderes. Só aparecem seções com conteúdo. Se houve candidatos e **todos foram validamente excluídos**, o renderizador produz a mensagem de edição vazia e o fluxo chega ao SMTP. Se **nenhum ato passou pelo filtro inicial**, o programa já encerrou antes da IA e do envio. [Regras da edição](../automations/ssp_sp/pautas_edicao.py) · [Prioridade e agrupamentos](../automations/ssp_sp/politica_editorial.py) · [Montagem e renderização](../automations/ssp_sp/relatorio_ssp.py) · [Limites e editorias](../automations/ssp_sp/config_relatorio_ssp.json)

## Como investigar uma publicação específica

O log imprime o caminho da auditoria da execução, em `<SSP_DOWNLOAD_DIR>/auditoria/<data-e-hora>/`. Use os arquivos **da mesma execução** para relacionar uma ref de chamada ao ato e ao destino editorial.

| Pergunta | Onde conferir |
|---|---|
| O extrator encontrou o ato? | Procure pelo título em `diario_oficial_consolidado.csv`, no diretório de trabalho do job. Ele é gravado antes do filtro. |
| O filtro o selecionou? | Procure pelo título ou texto em `candidatos.json`. O registro contém ID, texto integral, origem, páginas e URL. Para reproduzir o motivo da seleção, use os campos da linha original e `selecionar_publicacao` com a mesma versão de `regras_ssp.csv`. |
| O que o Gemini leu e respondeu? | Compare `prompt-N.txt` com `resposta-N.json` da chamada. Use a ref de publicação e os números de trecho. O número da chamada é compartilhado pelos contextos concorrentes. |
| Por que a pauta entrou, sumiu ou foi agrupada? | Na execução concluída, consulte `analises.json` e depois `boletim.json → rastreio`. Cada fato traz ID do ato, evidência, motivo, inclusão, seção, posição e membros do agrupamento. |
| A mensagem foi enviada? | `boletim.eml` mostra o conteúdo preparado e é gravado **antes** de abrir o SMTP. Para conferir o disparo, veja o resultado do envio no fim do log. O painel infere o status pela saída do script e pelo código de término. |

Se a execução parar durante a análise, os prompts e as respostas já gravados continuam na pasta daquela tentativa. O erro editorial aparece em `Falha na analise` na saída do script. O resumo do painel também pode exibir uma linha de progresso do PDF, porque o runner procura uma mensagem primeiro em `stderr`. [Artefatos e envio](../automations/ssp_sp/exec_diario_ssp.py) · [Interpretação do resultado pelo painel](../core/runner.py)
