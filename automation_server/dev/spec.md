# Prompta | Plataforma de diários oficiais

**Especificação de produto e implementação · branch `new-product` · 28 de novembro de 2026**

A equipe administra vários boletins com fontes, vocabulários e critérios editoriais próprios. O produto deve permitir que um administrador ajuste as regras de um diário, teste uma edição passada, acompanhe o processamento e decida sobre o e-mail que será entregue. O usuário autorizado consulta as edições anteriores e recebe respostas com referências às publicações.

Este documento orienta a implementação do projeto inteiro. As decisões técnicas vigentes para a nova branch estão em [Arquitetura do produto](../../docs/new-product/arquitetura.md). A [referência visual navegável](../../docs/new-product/painel.html) mostra a experiência pretendida com dados ilustrativos.

## 1. Ponto de partida e entrega de engenharia

No material fornecido, o repositório é `fsbholding/automacao-prompta`. A branch local desta entrega parte do commit `ffbd0358de6a271ae3b437acc268ad539492090f` de `main`. Nesse pacote, `development` e `main` divergiram e apenas `main` contém o oitavo diário, SSP. Ao integrar com um checkout mais recente, comparar os históricos e portar as correções posteriores, sobretudo as de seleção editorial SSP. Não substituir o HEAD da equipe por essa referência histórica.

| Componente existente | Responsabilidade no produto | Migração |
|---|---|---|
| `automation_server/core/jobs.py`, workflows e scheduler | Catálogo de diários e agendas ativas | Preservar os identificadores externos e importar horários com fuso explícito. Um agendador ativo por diário e ambiente. |
| `app.py`, `templates/`, `static/`, `src/dashboard/` | API de produto e console web | Migrar login, histórico, destinatários e agenda para casos de uso com autorização central. Redesenhar as jornadas completas. |
| `core/runner.py` e scripts `exec_*` | Coleta por adaptador e processamento em filas | Substituir subprocessos, threads e inferência de entrega por texto do log por estados persistidos e eventos de negócio. Extrair funções sem efeitos colaterais na importação. |
| CSVs, prompts e regras embutidas em Python | Política versionada por diário | Importar palavras, pesos, exclusões, regras especiais e formato editorial. Conservar a versão da configuração usada em cada resultado. |
| PostgreSQL com `execution_runs`, `platform_users`, `recipients`, `recipient_seeds`, `scheduler_jobs` | Fonte de verdade das operações | Migração aditiva com mapa de IDs, contagens antes/depois e teste de restauração. Históricos legados sem evidência ficam identificados como tal. |
| SMTP em vários scripts | Entrega exclusiva após aprovação | Extrair todos os pontos de envio, inclusive caminhos de erro, fallback e execução manual. Credencial SMTP apenas no worker de entrega. |

### Catálogo inicial e particularidades de migração

Conferir o catálogo da branch de integração e registrar diferenças antes de homologar. A rodada mínima cobre estes oito perfis, inclusive a variante de teste da Prefeitura.

| ID estável | Pasta legada | Fonte observada | Característica a preservar |
|---|---|---|---|
| `ssp_sp` | `ssp_sp` | DOE do Estado de SP, PDFs | Perfil editorial SSP e cadernos efetivamente aceitos pelo adaptador. Preservar páginas, atos, agrupamento e evidência. |
| `governo_sp` | `governo_sp` | DOE do Estado de SP, PDFs | Compartilha infraestrutura de coleta com SSP, mantém recorte editorial, pesos e destinatários independentes. |
| `governo_federal` | `diario_uniao` | INLABS, arquivos ZIP/XML | Autenticação por referência a segredo e processamento segundo a data da edição. |
| `dou_seta` | `dou_seta` | INLABS, arquivos ZIP/XML | Perfil e filtro específico de contexto ENEL. Testar separadamente do federal. |
| `automacao_rj` | `governo_rj` | IOERJ, navegador e PDF | Isolar execução Playwright e parser do RJ em worker com dependências próprias. |
| `pref_saquarema` | `saquarema` | Portal municipal e PDF | Seleção de edição pela data publicada e rastreabilidade até o PDF. |
| `prefeitura_diario` | `prefeitura` | ARQUIP, Prefeitura de São Paulo | Preservar regras por tipo/peso e observar a data efetiva da resposta em caminhos alternativos. |
| `prefeitura_diario_teste` | `prefeitura_teste` | ARQUIP, Prefeitura de São Paulo | Manter ID e versão de regras próprios. A modalidade de homologação é disponível para todos os oito. |

No snapshot, os oito CSVs têm respectivamente 161, 47, 89, 47, 85, 122, 70 e 70 linhas de dados na ordem da tabela. São referências de reconciliação desta base. A Prefeitura usa cinco colunas e outros arquivos usam três. Há codificações mistas e cabeçalhos com acentuação inconsistente. O importador deve registrar hash, codificação utilizada, contagem, erros por linha e correspondência com o formato de destino. Não deduplicar termos apenas pelo texto quando categoria, contexto ou peso diferirem.

**Regressão editorial específica da SSP.** A edição de 18/11/2026 entregue para comparação tem 70 itens visíveis. As três chamadas de abertura repetem o tema de adicionais durante licença de saúde. Na migração, consolidar pautas antes de selecionar os destaques, limitar esse tema a uma chamada quando os fatos permitirem e verificar se a nomeação dos nove alunos-soldados e a declaração de utilidade pública para a futura base da PM em Piraju disputam o topo pela relevância. Preservar a diferença entre nomeação e entrada em exercício, entre finalidade futura e obra entregue, e entre pessoas individualizadas e totais residuais. Conferir essas decisões com as fontes da edição. O volume de itens do relatório anterior não é meta de produção. O perfil SSP documenta o caderno estadual efetivamente consultado e só declara cobertura que o manifesto daquela execução comprovar.

## 2. Experiência e permissão

| Capacidade | Root | Admin de diário | Leitor |
|---|---|---|---|
| Criar, editar, bloquear usuários, atribuir roles e escopos | Global | Só com permissão delegada explícita e dentro de seu escopo | — |
| Criar, editar, aposentar roles e editar o catálogo de permissões atribuíveis | Global | — | — |
| Parametrizar palavras, negócio, qualidade, entrega e guardrails | Global | Diários atribuídos e limites da política global | — |
| Executar, escolher data, agendar, simular, reprocessar | Global | Diários atribuídos | — |
| Revisar, aprovar ou rejeitar | Com ação explícita auditada | Diários atribuídos com `review.decide` | — |
| Consultar boletins aprovados e chat histórico | Escopo global | Escopo atribuído | Escopo atribuído |
| Consultar execuções, custos e trilha de auditoria | Global | Operação dos seus diários. Auditoria de acesso exige permissão própria | Histórico editorial autorizado |

Roles personalizadas são conjuntos de permissões registradas pela aplicação. Toda atribuição tem escopo global ou lista de diários. A API resolve as permissões em cada operação, inclusive leitura de arquivos, busca, streaming, exportação e recursos filhos. A interface esconde ações indisponíveis. Root é identidade protegida de administração global, inclusive para recuperação de acesso, e usa o mesmo rito de aprovação da entrega.

**CRUD verificável.** Usuário tem e-mail normalizado e único, nome, estado, papéis, escopos, última atividade e versão de concorrência. Formulários para criar/convidar, pesquisar, editar, redefinir acesso, bloquear, reativar e remover logicamente. Bloqueio, remoção e revogação de papel invalidam sessões e consultas subsequentes. Roles têm nome único, descrição, permissões, escopo admissível e lista de usuários afetados. A exclusão de role em uso exige substituição transacional ou retorna conflito com a contagem de vínculos. Proteger o último root ativo em transação, inclusive sob duas requisições simultâneas. Impedir autoelevação e delegação de permissões que o administrador não possui. Bootstrap do primeiro root via comando seguro de uso único, MFA obrigatório para privilégios administrativos, segredo de sessão externo e cookies seguros.

## 3. Console web e redesign

Adotar React e TypeScript para o console e FastAPI para o backend. Usar uma área de trabalho persistente com navegação à esquerda, contexto do diário visível e ações primárias no cabeçalho de cada jornada. A revisão editorial é a tela central. Quem entra precisa identificar o que aguarda decisão, de qual edição se trata e qual seria o destino do e-mail.

| Tela | Ações e dados essenciais | Aceite de interação |
|---|---|---|
| Visão geral | Pendências de aprovação, execuções em andamento, falhas, tokens e última edição por diário. Filtros por diário, data e situação. | Clicar num indicador abre a lista já filtrada. Diferenciar edição ausente, sem pauta e falha técnica. |
| Diários e parametrização | Lista de perfis, cobertura, fonte, agenda e versão ativa. Abas Identificação, Palavras-chave, Regras de negócio, Qualidade, Guardrails, Destinatários e Versões. | Criar rascunho, editar, simular sobre amostra, comparar diferenças/impacto, publicar e restaurar como nova versão. Edição concorrente sinaliza conflito. |
| Nova execução | Escolha de diário(s), data da edição, modalidade, versão das regras, prévia do destino, estimativa de volume quando disponível. Atalhos hoje, ontem e última sexta. | O resumo mostra edição solicitada, fuso, momento da solicitação e destino efetivo antes de confirmar. Cada diário retorna um run próprio sob um lote. |
| Processamentos | Linha do tempo por etapa, artefatos, evidências de NLP, candidatos incluídos/excluídos, qualidade, consumo e motivo de falha. | Filtrar por data de edição **ou** data de execução. Reprocessar cria run filho e preserva o anterior. |
| Mesa de aprovação | Fila à esquerda, prévia HTML/texto do e-mail, edição/versão, fontes clicáveis, indicadores da qualidade e destinatários efetivos. | Aprovar versão explícita ou rejeitar com motivo. Diferença entre revisões visível. Se outra pessoa decidiu, atualizar a fila e mostrar decisão registrada. |
| Histórico e pesquisa com IA | Busca textual e conversa, filtros por diário/período, referência do boletim, ato e página, detalhes da cobertura e atraso do índice. | Cada afirmação factual relevante remete a uma evidência acessível. Pergunta sem suporte retorna cobertura insuficiente. |
| Administração de guardrails | Catálogo global e políticas por diário/agente, simulador, hits e versões. | Mostrar onde cada regra intercepta a execução e qual dado será bloqueado ou mascarado. Prévia mascarada. |
| Usuários e roles | Tabelas pesquisáveis, formulários com validação de campos, matriz de permissões, escopos e confirmação de revogações. | Mudança registrada com autor e efeito. Erros de permissão tratados também no servidor. |
| Auditoria e consumo | Abas Processamento, Tokens, Acessos e Alterações. Filtros por diário, usuário, agente, período, status e correlação. | Do agregado de tokens abrir as chamadas que compõem o total. Do aceite abrir versão, hash, autor e evento de entrega. |

**Linguagem visual.** Interface em português, datas locais e estados escritos por extenso. Fundo claro, navegação azul profunda, superfícies brancas, destaque verde-petróleo. Usar âmbar para espera, vermelho para bloqueio e verde para aprovado. Adicionar ícone e texto junto à cor. Tipografia de interface legível, escala 12–32 px, corpo 15–16 px, espaçamento em múltiplos de 4, tabela compacta com linhas adequadas ao toque. Desktop com duas colunas na revisão. No celular, fila e detalhe em telas sequenciais, barra de ação acessível por teclado. Prever carregamento, vazio com ação contextual, sem permissão, indisponibilidade de fonte, conflito, falha parcial e confirmação. Aceite com navegação por teclado, foco visível, rótulos acessíveis, contraste AA e larguras 360, 768 e 1440 px. A prévia deve renderizar o mesmo artefato imutável usado no envio.

## 4. Editor de regras em banco

Uma política publicada pertence a um diário e referencia versões imutáveis de palavras, regras de negócio, qualidade, guardrails, perfil editorial, modelo e formato. A publicação é atômica. O run guarda o identificador e o hash da política, o modelo, o parser e o grafo usados. Alterar a configuração durante uma execução afeta execuções futuras. Uma suspensão editorial recém-ativada, uma regra global de segurança mais restritiva ou uma revogação de acesso tem efeito imediato nas chamadas seguintes, com as duas versões registradas.

| Família | Campos editáveis e operações | Exemplo da simulação |
|---|---|---|
| Palavras e NLP | Termo/frase/padrão permitido, idioma, categoria, peso, variações, campos de busca, regra de fronteira, evidência forte/fraca, estado, vigência. CRUD, importação, exportação e comparação. | “PM” isolado em órgão alheio não seleciona SSP. O mesmo termo com unidade policial comprovada mostra trecho e regra que disparou. |
| Negócio | Condições tipadas `all/any/not`, campo, operador, valor, prioridade, ação incluir/excluir/agrupar/rotular, razão, desempate. Editor visual com prévia legível. | A regra SSP para materiais de rotina pode excluir uma pauta e preservar uma exceção por expansão de unidade. Perfil DOU SETA mantém seu próprio filtro. |
| Qualidade | Identificador do check, alvo item/grupo/edição, severidade, limite, ação reprovar/solicitar correção/avisar, exemplo e mensagem. | Falta de fonte em uma pauta pública bloqueia revisão. Texto longo pode voltar ao redator. Agrupamento soma atos ou processos conforme identidade comprovada. |
| Guardrails | Escopo global/diário/agente, fases e ações permitidas, parâmetros tipados, prioridade, modo simulação/aplicação. | Documento com identificador pessoal é mascarado antes de sair para o modelo conforme política. Ferramenta fora do escopo é bloqueada antes da execução. |

Permitir arquivar entidade referenciada. Restauração publica versão nova apontando para a anterior. Regras com padrões passam por compilação, limites de tamanho/tempo e simulação. Editor aceita catálogo de operadores implementados e dados validados, sem execução de código digitado. A precedência é explícita e testável. Guardrails mandatórios globais e autorização vencem qualquer regra local. No negócio, aplicar regras por prioridade, documentar resultado de empate e proibir publicação de conflito terminal não resolvido. Toda execução da simulação mostra amostra, resultado esperado/obtido e alteração de contagens, com possibilidade de usar edições já disponíveis sem disparar entrega.

### Suspensão de tema por orientação editorial

**Caso de uso.** A usuária informa que já consultou a pasta responsável e que o assunto recorrente deve sair da seleção até segunda ordem. Em **Revisão → Reportar tema**, informar a pauta e a orientação em linguagem natural. Vincular diário, execução, pauta e fonte de origem quando o pedido vier de um boletim. Também permitir iniciar de **Admin → Restrições de pauta** sem boletim. A sugestão do agente abre uma proposta estruturada. Se o pedido disser apenas “esse assunto” sem identificar inequivocamente a pauta, solicitar a identificação. Mostrar exatamente o tema interpretado para a usuária conferir.

| Ação | Comportamento obrigatório |
|---|---|
| Reportar | Usuário com acesso ao diário e capacidade `topic.propose` registra o pedido. O agente pode sugerir nome canônico, expressões equivalentes, contexto e exemplos positivos/negativos. A origem, a pessoa e o texto permitido pela política ficam registrados. O pedido fica **Proposto** até a decisão. |
| Confirmar a suspensão | Admin com `topic.manage` naquele diário, ou root, confirma nome, correspondências, abrangência, justificativa interna e início. O padrão “suspender o tema” cobre todas as categorias do diário. “Somente pautas propositivas” é opção explícita. “Até segunda ordem” mantém o término em aberto. Admitir término programado se solicitado. |
| Aplicar | Um candidato inequivocamente abrangido recebe `TOPIC_EMBARGO_MATCH`, referência à versão e evidência. É retirado antes da chamada ao redator. Demais pautas continuam. Um termo genérico ou só uma semelhança vetorial produz pendência de revisão quando a identidade for incerta. Mudança de título, paráfrase e mistura de temas no mesmo ato entram nos testes. |
| Alterar ou liberar | Exibir impacto e vigência. Registrar motivo, responsável e nova revisão em cada alteração, liberação ou recusa da proposta. Liberar volta a permitir a avaliação nas próximas seleções. Só um reprocessamento explícito gera novo resultado para uma edição antiga. |
| Auditar | Consultar quem pediu, quem confirmou, vigência, versões e execuções afetadas. Nomes e motivos internos ficam visíveis segundo permissão. A regra administrativa não se torna texto do boletim ou conteúdo do chat público. |

**Precedência e data.** O bloqueio editorial tem prioridade sobre palavra forte, peso, destaque e classificação propositiva, dentro do escopo confirmado. A vigência considera o instante da seleção ou da tentativa de publicação em `America/Sao_Paulo`, registrado em UTC. Uma execução de hoje para a edição de sexta também respeita uma suspensão já ativa hoje. Uma suspensão nova obriga a conferir os rascunhos em revisão e as entregas ainda pendentes. Havendo pauta atingida ou avaliação inconclusiva, bloquear o despacho, registrar o motivo e exigir revisão da versão corrigida. Entregas já aceitas pelo transporte e trilhas de execuções encerradas conservam o registro original.

### Histórico de atuação dos agentes

Em **Histórico e logs → Processamento → Abrir execução → Atuação dos agentes**, mostrar a sequência das etapas e tentativas, inclusive etapas puladas, repetições, correções e retomadas após revisão. O cabeçalho identifica diário, edição escolhida, horário real, execução, resultado e versão do relatório. Cada linha responde a quatro perguntas: o que chegou ao agente, qual ação ele tomou, que regra ou evidência sustentou essa ação e o que seguiu para a etapa seguinte.

| Campo no painel | Exemplo ilustrativo |
|---|---|
| Agente, etapa e tentativa | NLP · seleção · tentativa 1 |
| Ação e justificativa verificável | Excluiu 1 de 2 pautas. A expressão confirmada corresponde ao tema suspenso para esse diário. |
| Evidência navegável | Publicação P-01, página 12, termo ou identificador encontrado, guardrail GR-14 revisão 2. Autorizar a leitura da fonte no servidor. |
| Entrada e saída | Dois candidatos recebidos, um elegível para a redação. Mostrar a etapa que recebeu o remanescente. |
| Execução técnica | Início, fim, duração, versão do agente, tentativa, erro ou código de decisão. Modelo e tokens somente quando aplicáveis e medidos. |

No agente editorial, expor IDs elegíveis recebidos, versão do rascunho e fontes citadas. No agente de qualidade, exibir o check aplicado, a evidência e eventual devolução para correção. No agente de histórico, registrar recuperações autorizadas e referências consultadas na sessão de perguntas. Quando a pergunta parte de uma execução, vincular os dois contextos e verificar as permissões antes de navegar entre eles. Identificar as decisões humanas com o autor e horário próprios.

Persistir os eventos durante a execução e carregar a trilha mesmo após expiração da memória curta. A justificativa é uma descrição curta baseada em dados observados, com código de decisão, regra e referência. Restringir o esquema a esses campos. Excluir pensamento privado do modelo, tokens de raciocínio textual, prompts brutos e respostas internas integrais. Quando um provedor informar a **quantidade** de tokens de raciocínio, ela pode integrar as métricas de uso. Em execução antiga sem instrumentação, exibir “Atuação dos agentes indisponível para esta execução”. Identificar trechos mascarados e alterações de permissão.

**Aceite do fluxo.** (1) Reportar com perfil de usuária e confirmar com admin do diário. O estado ativo sobrevive a logout, reinício e mudança de worker. (2) Com a regra ativa, processar um ato propositivo que mencione um alias e um ato independente. Só o independente chega à redação. A busca global por termo genérico não deve eliminar outra pauta. (3) Em outro diário e fora da categoria confirmada, os mesmos atos seguem a respectiva política. (4) Liberar e reprocessar a mesma edição. A nova execução registra resultado próprio e a antiga continua apontando à versão aplicada. (5) Suspender entre aprovação e despacho e verificar impedimento real na entrega ainda pendente. (6) Abrir a trilha após o TTL e após retry de tarefa. Conferir ordem causal, contagens, ausência de duplicata e distinção das tentativas. (7) Negar leitura e mutação por usuário fora do diário, inclusive por URL direta e exportação. (8) Com todos os candidatos excluídos, a redação fica marcada como pulada e tem zero chamadas. Divergência semântica segue para julgamento humano.

## 5. Data de referência e primeira rodada

**Exemplo obrigatório de homologação.** Sábado **28/11/2026**, selecionar a edição de sexta-feira **27/11/2026**, fuso `America/Sao_Paulo`, para cada um dos oito perfis. A rodada usa **exclusivamente `rui.lima@fsbholding.com.br`**. A data identifica a edição a procurar. O relógio da execução registra o momento real de início e término.

1. O backend valida a data ISO, o escopo por diário e a modalidade `homologacao`. Rejeita data futura e mantém a data selecionada para cada adaptador, escrita no run, nas fontes, no cabeçalho e no histórico.
2. Uma requisição de lote cria oito execuções individuais. Exibir progresso e resultado por diário. Repetir o mesmo pedido com a mesma chave retorna os mesmos IDs. Ação deliberada de reprocessar gera nova execução ligada à original.
3. Cada fonte informa data efetiva, edição, caderno e arquivos encontrados. Quando houver várias edições no dia, registrar as analisadas e a cobertura do perfil. Se a fonte não publicou nessa data, marcar `SEM_EDICAO`. Uma falha de autenticação, timeout ou parsing tem estado próprio de falha. Em homologação, buscar estritamente 27/11. Qualquer mecanismo legado que encontre outra data deve reportar a divergência.
4. Toda configuração legada de destinatários comerciais fica inoperante na primeira rodada. Resolver no backend e reconferir no worker de entrega o envelope efetivo e os cabeçalhos, com To único, Cc/Bcc vazios e sem cabeçalhos de redirecionamento. Bloquear divergência. O admin vê o destino efetivo antes do aceite. Entrega externa só no teste de aceitação escolhido, após aprovação individual. Unitários e integração automatizada usam transporte local de captura.
5. Guardar matriz por diário com edição solicitada e efetiva, volume de atos/candidatos/pautas, checks, versão do boletim, decisão, destino e recibo ou motivo da ausência. Uma fonte indisponível não simula sucesso. Um teste com fixture confirma o comportamento e permanece identificado separadamente da verificação com a edição real.

## 6. Regras de publicação, histórico e pesquisa

- Após download e extração, o agente NLP aplica regras determinísticas e grava o conjunto temporário de candidatos com evidência, inclusive contagens de descarte. O agente editorial recebe referências a lotes completos. A consolidação reúne os lotes da mesma edição antes do ranking. O agente de qualidade verifica fontes, cobertura, fidelidade, duplicidade, unidade das contagens e regras do diário.
- Resultado aprovado pela qualidade cria a versão em revisão. A decisão humana contém versão, hash, envelope, usuário, horário e motivo obrigatório na rejeição. Revisar ou regenerar conteúdo cria nova versão e requer novo aceite. Rejeição encerra a possibilidade de envio daquela versão. Qualidade bloqueante precisa ser resolvida antes de submeter ao admin.
- O admin consulta o resultado recente na tela de execução e reabre o boletim aprovado após expirar a memória curta. O histórico operacional guarda também falhas, rejeições e versões com permissão administrativa. A pesquisa editorial padrão usa versões aprovadas vigentes. Consultas administrativas sobre falhas, consumo e rejeições leem o histórico operacional com controles próprios.
- O chat devolve texto, citações, período e cobertura pesquisados. Para “quantos boletins foram rejeitados?” usar agregação SQL autorizada. Para “quais edições trataram de expansão de delegacias?” recuperar trechos indexados e vincular fontes. Para perguntas mistas, combinar ambas as evidências. Chat não altera cadastros nem aprova ou envia relatórios.
- Nenhuma regra editorial particular da SSP deve ser transplantada como padrão dos demais clientes. O perfil SSP incorpora a consolidação antes dos destaques, distinção ADPJ/outros adicionais, tratamento de cursos e processos, editorias corretas e referências por ato/página. Os casos de 17 e 18/11 seguem como regressão editorial própria.

## 7. Contratos HTTP mínimos

Prefixo `/api/v1`. Escritas requerem sessão autenticada e proteção CSRF quando a sessão usa cookie. Aplicar autorização no recurso, paginação por cursor e filtros tipados. Todos os comandos assíncronos retornam IDs e link para acompanhamento. `409` representa conflito de versão ou estado, `422` regra de entrada inválida, `401/403` autenticação/autorização, `404` para recurso não visível segundo política uniforme.

| Recurso | Operações | Contrato relevante |
|---|---|---|
| Sessão | login, MFA, logout, `GET /me`, revogar sessões | Identidade, roles e escopos efetivos. Auditar êxito e falha. |
| `/users`, `/roles` | POST, GET lista/detalhe, PATCH, DELETE e atribuições por usuário | Versão esperada em PATCH/DELETE. Papel e escopo validados em conjunto. |
| `/journals/{id}/policies` | Criar versão, editar rascunho, CRUD das coleções de regras, simular, publicar, consultar diff e restaurar | Resposta da simulação inclui IDs de regras, evidências e impacto. `If-Match` em mutações concorrentes. |
| `/guardrails` | CRUD de política global, simulações e eventos de aplicação | Gestão global só com permissão específica. Gestão local pelo editor de diário. |
| `/journals/{id}/schedules` e `/recipients` sob o diário | CRUD, ativação e prévia do destino | Política de homologação aplicada na resolução efetiva. |
| `POST /run-batches`, `GET /run-batches/{id}` | Criar lote e consultar resultados individuais | `journal_ids[], edition_date, mode`, cabeçalho `Idempotency-Key`, resposta 202. |
| `/runs`, `/runs/{id}` | Listar, obter detalhe, etapas, uso, versões e reenfileirar por comando específico | Reprocessamento cria `parent_run_id`. Retry técnico guarda o mesmo run e tentativa distinta. |
| `/reviews`, `/reports/{id}/versions/{v}/preview` | Fila por escopo e prévia renderizada | Resposta inclui hash, fontes, qualidade e envelope efetivo. |
| `POST /reports/{id}/versions/{v}/decisions` | Aprovar ou rejeitar | `decision, expected_hash, reason?`, idempotência e verificação de versão vigente. |
| `/history/search`, `/conversations/{id}/messages` | Busca, pergunta e resposta citada | Filtros intersectionados com ACL no servidor. Sessão de conversa vinculada ao usuário. |
| `/audit/events`, `/usage`, `/index/jobs` | Listar, filtrar, agregar e reconciliar | Campos mascarados e escopo autorizado. Distinguir consumo medido de estimado. |

Exemplo de solicitação da primeira rodada. O cliente não define destinatário no payload.

```json
{
  "journal_ids": ["ssp_sp","governo_sp","governo_federal","dou_seta","automacao_rj","pref_saquarema","prefeitura_diario","prefeitura_diario_teste"],
  "edition_date": "2026-11-27",
  "mode": "homologacao"
}
```

## 8. Implementação por incrementos

| Incremento | Entrega | Verificação antes de prosseguir |
|---|---|---|
| 1. Base de migração | Inspecionar branch atual, conciliar oito perfis, documentar fontes, horários, usuários/roles e campos legados. Restaurar cópia isolada de banco e volumes. | Contagens por entidade, reconciliação dos CSVs, checksums e inventário de dependências por adaptador. |
| 2. Produto administrativo | Identidade e RBAC, novo shell web, cadastro de diários, políticas versionadas, simulador e auditoria de alterações. | Root e admin restrito operam em sessões distintas, restauração reproduz resultados da política publicada. |
| 3. Pipeline vertical | Data explícita, outbox, Celery/RabbitMQ, LangGraph e memória curta. Percorrer edição SSP de referência com regras testadas. | Reinício e reentrega mantêm identidade e cobertura. Falta de fonte ou lote impede aprovação. |
| 4. Aprovação e entrega | Fila humana durável, HTML/texto congelados, rejeição com correção, entrega homologada e rastreada. | Revisão antiga, concorrência, rejeição e envelope indevido não geram envio. |
| 5. Expansão da cobertura | Portar adaptadores restantes e executar os oito perfis com data comum, políticas independentes e comparação com o legado em paralelo. | Verificação por perfil. O legado e o produto não enviam o mesmo boletim ao mesmo público. |
| 6. Conhecimento e operação | Índice vetorial dedicado, agente do histórico, dashboards, observação por agente, auditoria, documentação de operação e restauração. | Consulta com fontes, isolamento entre usuários, atualização de índice, custo por execução e recuperação da infraestrutura. |

Migrações em etapas aditivas, compatíveis com a versão anterior durante a transição. Atribuir roles legadas por mapa explícito, conferir credenciais de acesso sem registrar seus valores e exigir redefinição segura se o hash legado não for compatível. Importar cron/fuso, preservar dias da semana entre convenções GitHub/serviço. Importar históricos com proveniência e marcar ausência de evidência ou de tokenização. Validar com contagens, amostras e relatórios de divergência. Preservar logs e backups históricos fora da imagem de implantação. Nunca usar credenciais, dumps, segredos de sessão ou destinatários presentes no pacote como dados de demonstração.

Ativar por diário, com agenda do novo produto inicialmente suspensa. Comparar o mesmo dia nos dois sistemas em modo de simulação. Transferir a responsabilidade de agendamento/envio em uma operação controlada. No rollback, pausar agenda e consumidor de entrega novos, reconciliar a outbox e recibos, preservar dados e só então reativar o caminho anterior para edições futuras. Não reenviar edições confirmadas.

## 9. Testes e condições de aceite

O pacote da branch inclui testes unitários das regras da SSP, integração do catálogo com os arquivos reais dos oito perfis e testes de navegação do protótipo em `automation_server/tests/new_product/`. Os testes abaixo são obrigatórios durante a implementação das capacidades correspondentes. A aprovação do produto exige integração com serviços reais isolados, inclusive consumo efetivo de mensagens por worker.

| Grupo | Ensaio | Observação exigida |
|---|---|---|
| U01 – regra e data | Acentos, fronteira de termos, pesos, exclusão contextual, empate, edição estrita e data futura | Conjunto de IDs e razões exatamente esperados. Um resultado de data diferente não entra na edição. |
| U02 – política e qualidade | Publicação simultânea, versão fixada, ausência de fonte e total incoerente | Uma versão publicada por vez. Erro bloqueante impede revisão. Aviso fica visível. |
| U03 – autenticação e RBAC | Leitor tentando editar, admin tentando promover a root, perda do último root, diário alheio | Ação negada em domínio/API. Acesso revogado vale também para conversas existentes. |
| U04 – uso de modelos | Interceptor mascara entrada, bloqueia tool, rejeita saída e registra uso em retry | Modelo não recebe campo bloqueado. Retry conta como tentativa distinta, sem duplicar medição da mesma chamada. |
| U05 – aprovação | Alterar texto, remetente, assunto, anexo ou envelope depois da prévia | Hash diverge e exige revisão. Duas decisões concorrentes admitem uma decisão vigente. |
| I01 – infraestrutura | Subir PostgreSQL, RabbitMQ, worker Celery, Qdrant, armazenamento e SMTP de captura em compose isolado | Requisição HTTP inicia um run observado no banco e processado pelo worker real, com adaptador externo e LLM simulados na borda. |
| I02 – fluxo completo | Publicar regra, executar edição por data, abrir revisão, aprovar e capturar mensagem | Uma mensagem, envelope exclusivo do piloto, versão e hash iguais à prévia. Antes da decisão, caixa vazia. |
| I03 – rejeição e reinício | Parar todos os workers durante revisão, retomar, rejeitar, corrigir e aprovar nova versão | Versão antiga permanece rejeitada. A nova exige aprovação própria e há um único envio elegível. |
| I04 – falhas distribuídas | Derrubar worker após commit de etapa, broker temporariamente indisponível, tarefa duplicada e perda de conexão no fim do SMTP | Recuperação pela outbox/checkpoint, deduplicação e estado incerto de SMTP sem retry cego. |
| I05 – conhecimento | Aprovar v1, indexar, consultar, aprovar v2, revogar acesso e reconstruir índice | Citações corretas, sem duplicata de versão vigente e sem vazamento por busca, contagem, conversa ou cache. |
| I06 – expiração | Expirar intermediário após conclusão e manter run ainda em revisão por vários dias | Histórico, fontes preservadas e aprovação continuam acessíveis. Espera humana libera o worker. |
| I07 – segregação | Mesma fonte física em perfis diferentes e dois admins com escopos distintos | A regra do SETA não altera Governo Federal. Listas, métricas, buscas, exports e links de artefato respeitam ACL. |
| E01 – configuração | Navegador do admin, CRUD completo, simulação com amostra, publicação e rollback de versão | Evidência visual dos estados e dos efeitos no próximo run. |
| E02 – primeira rodada | Os oito IDs na edição 27/11/2026 acionados em 28/11 | Oito resultados individualizados. Nos casos aprovados, somente Rui recebe. Ausência real de edição fica registrada. |
| E03 – operação | Conferir uso, trilha de login, custo estimado e histórico de processamento | Totais reconciliáveis por diário, agente e tentativa. Dados sem medição aparecem como indisponíveis. |

**Critério final.** Entregar uma execução reproduzível por perfil com política identificada, evidências de NLP e qualidade, revisão verificável e histórico consultável. Documentar por diário os resultados reais, defeitos e limitações da fonte. Publicar o guia de operação e a arquitetura correspondente à versão entregue.

### Reprodução dos testes entregues

A partir da raiz do repositório, executar a caracterização do catálogo e a seleção SSP com Python 3.

```sh
python -m unittest discover -s automation_server/tests/new_product -p 'test_*.py' -v
```

O ensaio de interface usa a biblioteca Python `websockets` com API síncrona e um navegador Chromium de teste. Instalar as dependências somente no ambiente de testes. Definir `CHROMIUM_BIN` se o navegador tiver outro nome. O teste abre o HTML local em um perfil temporário e exercita a navegação nas larguras de 360, 768 e 1440 px.

```sh
python automation_server/tests/new_product/validar_painel.py -v
```

Nesta revisão passaram **16 testes**. São cinco unitários da SSP, três de integração do catálogo com arquivos reais, quatro de integridade relacional em SQLite isolado e quatro no navegador. O protótipo persiste orientações, revisões e trilhas simuladas no IndexedDB do navegador. A aprovação de e-mail ilustrativa permanece na sessão. A migração PostgreSQL e os interceptores LangChain devem ser homologados em conjunto com os serviços da aplicação. Os cenários I01–I07 e E01–E03 da aplicação exigem a implementação dos serviços e a homologação em ambiente isolado.
