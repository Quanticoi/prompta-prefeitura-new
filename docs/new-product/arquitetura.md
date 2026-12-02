# Arquitetura da plataforma Prompta

**Referência de implementação para a branch `new-product` · edição 1.0**

Esta é a arquitetura-alvo do produto definido na [especificação](../../automation_server/dev/spec.md). As descrições legadas do dashboard documentam o sistema anterior. Durante a migração, indicar no índice de documentação qual versão está em operação por diário. A mudança de arquitetura abrange todos os perfis. A validação editorial de cada um continua independente.

## 1. Topologia e responsabilidade

A proposta adota um backend modular Python, um console React/TypeScript e processos Celery independentes para escalar as cargas. LangGraph controla estados e decisões da execução editorial. RabbitMQ distribui trabalho. PostgreSQL guarda os registros necessários para reconstruir o que ocorreu. Qdrant roda em container próprio com volume persistente. Um armazenamento de objetos guarda os PDFs, os documentos de origem e as versões renderizadas.

```mermaid
flowchart TD
    Web["Console React"] --> API["API FastAPI"]
    API --> DB["PostgreSQL"]
    Beat["Agendador Celery Beat"] --> Broker["RabbitMQ"]
    DB --> Out["Publicador de outbox"]
    Out --> Broker
    Broker --> Ed["Workers de coleta e edição"]
    Broker --> Del["Worker de entrega"]
    Broker --> Ix["Worker de indexação"]
    Ed --> Src["Portais oficiais"]
    Ed --> Obj["Objetos e fontes"]
    Ed --> DB
    Ed --> LC["Modelos via middleware"]
    Del --> DB
    Del --> Obj
    Del --> Mail["SMTP"]
    Ix --> DB
    Ix --> Vec["Qdrant"]
    API --> Chat["Grafo de consulta histórica"]
    Chat --> DB
    Chat --> Vec
    Chat --> LC
```

| Serviço lógico / container proposto | Uso operacional e acesso |
|---|---|
| `prompta-web`, `prompta-api` | Única entrada pública via proxy TLS. Console usa API autenticada. Downloads autorizados por recurso e com validade curta. |
| `prompta-scheduler`, `prompta-outbox` | Beat em instância única ou com eleição. A tarefa de tick procura agendas vencidas no banco, cria o run de forma idempotente e grava a outbox. O publicador recupera pendências mesmo depois de falha de broker. |
| `prompta-worker-source` | Coleta/PDF/XML/browser. Limites próprios de CPU, memória e concorrência por portal. Sem credenciais de envio. |
| `prompta-worker-editorial` | NLP, grafo editorial, controle de qualidade e processamento de lotes. Escalar por latência, quota e orçamento do provedor. |
| `prompta-worker-delivery` | Único processo com acesso SMTP. Recebe referência a decisão, verifica hash, política de entrega e estado em banco. |
| `prompta-worker-index` | Fragmentação, embeddings, upsert no Qdrant e reconciliação de índice. Reprocessamento de índice não reabre aprovação nem chama SMTP. |
| `prompta-postgres`, `prompta-rabbitmq`, `prompta-qdrant`, `prompta-objects` | Rede privada. Volumes e credenciais distintos. S3 compatível para desenvolvimento, por exemplo MinIO. Qdrant é índice derivado e reconstruível. Utilizar Postgres para checkpoints e memória curta com expiração nesta primeira arquitetura. |

Compose único em `automation_server/deployment/compose.yml` é a convenção proposta para a nova branch. Perfis para testes podem ativar SMTP de captura. Passar segredos por ambiente/secret store. Usar migrations em job único, healthcheck/readiness, usuário não privilegiado e builds com dependências fixadas. Dados preexistentes devem ser montados somente após validar mapeamento e backup. Para homologação, volumes, broker/vhost, banco, bucket e coleção separados dos de produção.

## 2. Domínios e dependências

| Contexto DDD | Agregados e decisões | Portas de saída |
|---|---|---|
| Identidade e acesso | Usuário, role, concessão por diário, sessão, capacidade de delegar | Repositórios, verificador de credenciais/MFA, relógio e auditoria |
| Catálogo e políticas | Diário, fonte, agenda, política publicada, regra e versão de guardrail | Leitura de amostras, registro de versões, segredo por referência |
| Processamento | Edição, execução, tentativa, publicação e evidência. Seleção por data, cobertura e idempotência | Adaptador de fonte, objetos, repositório de run, distribuidor de trabalho |
| Redação e qualidade | Candidato, pauta, versão do boletim, avaliação de qualidade | Cliente de modelo governado, renderizador, política do diário |
| Revisão e entrega | Decisão, versão aprovada, envelope, tentativa de entrega | Repositório de decisão e outbox, transporte de e-mail |
| Histórico e conhecimento | Documento histórico, chunk, sessão de perguntas, referência citada | Índice vetorial, provedor de embedding, consultas SQL pré-definidas |
| Auditoria e consumo | Evento imutável, medição por chamada e projeção de custo | Armazenamento append-only, exportação permissionada, métricas |

Estrutura proposta sob `automation_server/src/prompta/` com pacotes por contexto e, dentro de cada um, `domain/`, `application/`, `adapters/`. Interfaces concretas da API, Celery e LangGraph ficam no diretório `entrypoints/`. Um `bootstrap/` injeta os adaptadores. Frontend em `automation_server/web/`, migrations e testes com estrutura própria. Manter o app antigo disponível como caminho de retorno até a troca de tráfego.

**Clean Architecture e SOLID verificáveis.** Domínio usa Python e tipos próprios. Aplicação coordena comandos e define protocolos pequenos como `EditionSource.fetch(date)`, `CandidateStore.save_batch`, `ModelGateway.generate`, `ReviewRepository.decide` e `DeliveryTransport.send`. Adaptadores importam esses contratos. Exigir que novos adaptadores aceitem a data explícita, reportem a origem e passem pela mesma suíte de contrato. Cada objeto tem um motivo definido de mudança, por exemplo autorização no domínio de acesso, renderização na redação e envio na entrega. Adicionar fonte, estratégia de filtragem ou provedor por registro de implementação, evitando condicionais por diário dentro do orquestrador. Verificação de importações em CI impede FastAPI/Celery/LangChain/ORM em domínio e acesso direto de um contexto às tabelas privadas de outro. A prova de substituição é executar um caso de uso com adaptador real e de teste sob o mesmo contrato.

## 3. Grafo editorial

Um grafo persistente por execução, identificado por `thread_id=run_id`. O schema de estado contém referências tipadas e versões. O lote completo, o PDF e o texto de todos os atos não devem viajar a cada transição. Exemplo de campos: `run_id, journal_id, requested_edition_date, actual_edition_date, policy_snapshot_id, input_manifest_id, nlp_batch_ids, draft_version_id, quality_result_id, revision_no, review_id`. Cada transição grava evento com tentativa e correlação.

```mermaid
flowchart TD
    C["Edição baixada e conferida"] --> N["Agente NLP"]
    N --> T["Catálogo de trechos no OpenSearch"]
    T -->|IDs autorizados da execução e hash conferido| L["Agente editorial"]
    L --> G["Consolidação global"]
    G --> Q{"Agente de qualidade"}
    Q -->|Correção limitada| L
    Q -->|Bloqueio| B["Pendência registrada"]
    Q -->|Apto| R["Prévia imutável"]
    R --> H{"Revisão do admin"}
    H -->|Rejeita| J["Versão rejeitada"]
    H -->|Aprova| A["Entrega autorizada"]
    A --> D["Outbox de entrega"]
    A --> I["Outbox de indexação"]
```

| Etapa | Entrada → saída | Ferramentas e critério de sucesso |
|---|---|---|
| Coleta e extração | Perfil, recorte e data → manifest com edição, hashes, cadernos, URI e resultado por arquivo | HTTP, parser ou navegador apenas para destinos previstos pelo adaptador. Diferenciar publicação ausente, lacuna de caderno, falha de acesso e fonte parcial. |
| **Agente NLP** | Manifest + política → publicações, candidatos, razões, termos, pesos, critérios e trechos | Nó determinístico local com normalização, tokenizer/lematizador quando o perfil exigir, filtros estruturais e identificação de origem. Versão do parser acompanha a evidência. Salvar lote temporário antes de despachar o editorial. |
| **Agente editorial LLM** | Referências a candidatos e perfil → decisões e sínteses por ID | Modelo com saída estruturada via LangChain. Pode ler apenas evidência daquele run. Não recebe credenciais, permissão de envio ou ferramentas administrativas. |
| Consolidação | Saídas de todos os lotes → pautas e relatório versionado | Validar IDs e completude, agrupar fatos equivalentes, preservar fontes e estágios, recalcular quantidades e aplicar ranking global. Regras específicas do diário são parâmetros versionados. |
| **Agente de qualidade** | Dados da fonte, decisões e rascunho → findings, severidade, trechos, ação por check | Validadores determinísticos de cobertura, números, links, política, duplicação e formato. Avaliação semântica independente via modelo governado para relevância/fidelidade; evidência obrigatória. Resultado por check `pass/warn/fail`. |
| Revisão humana | Boletim apto, hash, envelope e eventuais avisos → decisão | Interrupção LangGraph persistida e retomada autenticada. Renderização e aprovação fora das ferramentas dos agentes. |
| **Agente do histórico** | Pergunta e escopo de sessão → resposta com citações | Grafo separado, somente leitura, com ferramentas limitadas a busca de trechos, leitura autorizada e agregações parametrizadas. |

Instrução de correção contém somente findings e IDs afetados. Proposta inicial de no máximo duas rodadas automáticas, teto de tokens/custo por run e timeout por etapa. Um erro de qualidade novo ou persistente encerra em bloqueio com motivos. Um erro de transporte temporário usa a política de retry da etapa e não consome a contagem de revisões editoriais. Toda nova síntese é submetida aos mesmos validadores. Conteúdo sem candidatos elegíveis após processamento completo pode produzir um boletim breve de ausência se configurado, também sujeito à revisão. Ausência de edição tem estado próprio.

### Execução distribuída sem dupla orquestração

**Fluxo implementado.** O comando manual e a agenda passam por `api.enqueue`. A outbox em PostgreSQL coordena o despacho para Celery. O worker de coleta chama o adaptador do diário, arquiva os originais e executa `rules.evaluate` sobre as publicações usando a política versionada de palavras-chave. Essa seleção é determinística. O worker editorial chama `graph.advance`, que orquestra a preparação da versão, a interrupção para revisão humana e a retomada.

Durante a preparação, o catálogo divide o texto das publicações selecionadas em trechos de até 3.000 caracteres. Cada documento no OpenSearch identifica execução, diário, data, modalidade, política, regras correspondentes, ato, página, arquivo de origem, posição e SHA-256 do texto. O ID deriva do conteúdo e da proveniência. Repetir a gravação da mesma execução reutiliza os IDs. O serviço tem volume próprio e rede interna. A cada edição agendada o catálogo é alimentado pelo mesmo caminho do processamento manual.

A redação busca por ID os trechos elegíveis daquela execução e verifica o hash antes de enviar o lote à LLM. O agente de consolidação reúne pautas quando há vários lotes. O agente de qualidade verifica fidelidade, e o código confere cobertura das referências antes de salvar a prévia. O boletim conserva os IDs e hashes nas evidências. O índice vetorial em Qdrant continua destinado à consulta dos boletins aprovados.

Em **Processamentos**, a equipe acompanha as etapas em andamento, tentativas e chamadas de modelo. Os horários ficam em PostgreSQL. O tempo de processamento soma as tentativas dos workers de coleta e preparação editorial e exclui a espera pela aprovação humana.

O consumidor Celery adquire um bloqueio por tarefa em PostgreSQL. Para preparação ou retomada, adquire também o bloqueio da execução e carrega o checkpoint LangGraph. Na preparação, os lotes de redação e seus retornos de qualidade são processados dentro do worker editorial. Ao chegar à revisão, o grafo persiste o checkpoint e libera o worker. A retomada usa a decisão registrada no banco.

No nó de revisão, criar artefato e review com chave idempotente **antes** do nó que chama `interrupt()`. A API persiste a decisão e a retomada de forma atômica e responde após commit. Worker retoma o mesmo thread via `Command(resume=...)` e revalida versão/decisão já gravadas. LangGraph pode reexecutar o início do nó interrompido. Manter SMTP e mutações não idempotentes fora desse nó. O callback de revisão só transporta o ID da decisão para releitura no servidor.

Filas propostas: `source`, `nlp`, `editorial`, `quality`, `resume`, `delivery`, `index`, com bindings por competência dos workers. Mensagens JSON pequenas com ID e versão do contrato. RabbitMQ com filas duráveis, mensagens persistentes, confirmação de publicação, retry finito, backoff/jitter, fila de exceções e redrive auditado. Tarefas idempotentes de coleta e computação podem usar late ack; configurar explicitamente perda de worker, limites de tempo, prefetch e concorrência por fornecedor. Reservar capacidade para entrega/revisão. Para chamadas de modelo, guardar ID de tentativa e resposta antes de iniciar dependentes. Se o provedor receber duas tentativas cobradas, contabilizar ambas.

## 4. Guardrails nativos do LangChain

O editor grava definições declarativas. Um compilador de política traduz os tipos aprovados para instâncias de middleware. Agentes que chamam o modelo são construídos por uma fábrica central com `create_agent(..., middleware=[...])`. Um nó LangGraph sozinho ou uma chamada direta ao SDK do fornecedor não executa automaticamente esses interceptores. Migrar chamadas editoriais, de qualidade e de chat para essa fábrica. Tratar embeddings em adaptador próprio com verificação de dados antes da transmissão.

| Fase | Hook/ponto | Efeito verificável |
|---|---|---|
| Entrada da conversa/execução | `before_agent` e montagem do contexto confiável | Resolver identidade e política ativa no servidor, rotular documentos externos como dados, limitar entrada e aplicar proteção de dados conforme o perfil. |
| Toda chamada de modelo | `wrap_model_call` ou versão assíncrona | Validar contexto, orçamento, modelos autorizados e destino, mascarar quando configurado, invocar handler permitido e capturar uso/tempo/erro. |
| Ferramenta | `wrap_tool_call` ou versão assíncrona | Validar ferramenta, argumentos, diário, usuário e run antes de invocar handler. Reobter autorizações antes de recuperar conteúdo. |
| Resposta | Inspeção da resposta de modelo e `after_agent` para saída final | Validar schema, vazamento de campos, citações e política de divulgação. Bloquear ou encaminhar para correção. Bufferizar a saída quando o check precisar ver o texto completo antes de exibi-lo. |

Controles globais obrigatórios são aplicados em código e só podem ser parametrizados dentro de faixas autorizadas. Regras locais ganham efetividade após publicar versão. Middleware pode bloquear, mascarar ou registrar alerta, conforme ação e severidade. Em política mandatória inválida ou indisponível, bloquear a chamada e registrar código de falha. O agente de qualidade avalia mérito editorial e evidência do conteúdo; a revisão humana continua sendo decisão de entrega. Para homologar interceptação, instrumentar o cliente de modelo e o handler de ferramenta e observar zero invocações quando uma regra prévia bloqueia. Testar também fluxos de retry e chamadas assíncronas.

## 5. Memória, armazenamento e indexação

| Registro | Dono e chaves importantes | Ciclo de vida e leitura |
|---|---|---|
| `users, roles, permissions, role_permissions, user_role_scopes, sessions` | Identidade. E-mail único e PK/FK nos vínculos. | Revogação por estado e versão da autorização. Exclusão lógica preserva trilha de decisões. |
| `journals, source_profiles, schedules, recipient_sets, policy_versions, keyword_rules, business_rules, quality_rules, guardrail_versions` | Catálogo e políticas. Versão única por diário e um snapshot publicado por vez. | Rascunho editável e versões publicadas imutáveis. Associação de cada run à versão usada. |
| `run_batches, runs, stage_attempts, source_editions, artifacts, publications` | Processamento. IDs da edição, data solicitada/obtida, hash e URI do artefato, página, trecho e parser. | PostgreSQL guarda metadados. Originais e prévias ficam em objetos versionados. Autorizar leitura a cada acesso. |
| `working_batches, candidate_decisions` e checkpoints LangGraph | Processamento. Chave run/etapa/lote/versão e lease. | Memória curta durável. TTL proposto de 72 h **após** conclusão e fixação de evidência de longo prazo. Runs em revisão ou recuperação ficam protegidos. |
| `reports, report_versions, report_items, item_evidence, quality_findings, reviews, review_decisions` | Redação/revisão. Cada versão referencia snapshot, fontes e revisão anterior. | Guardar texto final, fatos, evidência suficiente, decisão e hash após expiração dos temporários. Versões históricas têm ACL por status. |
| `outbox, deliveries, delivery_attempts, index_jobs` | Operação. Chaves semânticas únicas para decisão, envio e revisão do índice. | Transação local gera evento durável. Retry observa versão, estado e destino. |
| `index_documents, index_versions, conversations, messages, citations` | Conhecimento. Identidade do relatório/versão, chunk e política de acesso. | Histórico editorial consultável no Postgres/objetos. Qdrant contém vetores e chaves para reidratar. Conversas e contexto curto têm retenção configurável. |
| `access_events, audit_events, model_calls, usage_ledger` | Auditoria. IDs de usuário/diário/run/agente/tentativa e timestamps. | Trilha de alteração com valores seguros e versões antes/depois, acessos permitidos/negados, consumo real ou estimado. |

Propor TTL da memória curta, retenção de conversas e prazo de retenção dos históricos por finalidade, todos visíveis na política operacional. Antes da limpeza validar que fontes citadas, texto aprovado e evidência de contagens estão preservados. Auditoria de aceite e histórico aprovado têm retenção própria. Restaurar um backup exige restaurar a relação banco/objetos na mesma janela e reconstruir o índice a partir dos documentos ativos.

**Indexação.** Quando uma versão aprovada se torna vigente, emitir `ReportApproved` e criar job de indexação na mesma transação da mudança de estado. Dividir por pauta ou trecho com contexto de diário, edição e fonte. Upsert por ID determinístico da versão/chunk/perfil de embedding. Payload filtrável com `journal_id, edition_date, report_id, version, visibility, mode, source_id`. Indexar campos de filtro. Versionar provedor, dimensão e modelo de embedding. Em mudança incompatível, criar coleção nova, reconstruir, conferir amostra e trocar alias.

**Histórico acessível mesmo com atraso do índice.** O admin pode consultar imediatamente a versão aprovada na API. SSE ou polling mostra estado de indexação. O chat filtra no Qdrant por diários autorizados, modalidade, período e visibilidade; ao reidratar trechos no banco, confirma ACL e versão vigente. Uma revogação, remoção ou substituição entra em vigor no acesso mesmo durante atraso na remoção dos vetores. Separar homologação de produção por padrão, com inclusão de teste apenas para usuário autorizado e filtro explícito.

**Perguntas operacionais.** A memória curta da conversa mantém contexto recente por usuário/sessão, com resumo e TTL. Cada turno recalcula o escopo, inclusive referências recuperadas em mensagens anteriores. Respostas citam o boletim/ato e a página ou evidência de execução. Contagens de atos, processos, tokens ou falhas usam consultas tipadas com unidade e filtro definidos, executadas em SQL parametrizado e em leitura. Respostas sem trechos suficientes declaram a cobertura e oferecem os registros localizados. A falha do índice não bloqueia um envio aprovado, e a falha do SMTP não apaga a aprovação.

## 6. Consistência da revisão e da entrega

**Estados do processamento:** SOLICITADO → COLETANDO → FILTRANDO → REDIGINDO → VALIDANDO → EM_REVISAO. Saídas alternativas SEM_EDICAO, FALHA_TECNICA, BLOQUEADO_QUALIDADE e CANCELADO. SEM_PAUTA é um resultado editorial com cobertura completa. Se o perfil optar por comunicá-lo, percorre validação e revisão. REJEITADO e APROVADO identificam decisão por versão. Resultado da entrega e resultado da indexação são estados ortogonais.

O hash de aprovação é calculado sobre uma representação canônica com versão do contrato, assunto, remetente, To/Cc/Bcc efetivos, HTML e texto congelados, anexos/hash e identificação da versão. A prévia recupera esses mesmos bytes. Aprovar exige status EM_REVISAO, qualidade apta, capacidade no diário e hash vigente. Usar lock de linha ou compare-and-set, chave única da decisão e unidade de trabalho transacional. Rejeição exige motivo. Uma correção produz rascunho filho. Quando a configuração de destinatários muda, invalidar a intenção pendente ou submeter nova versão/envelope, sem substituir destinatários na hora de enviar.

**Entrega efetiva.** Uma linha de entrega por versão/envelope aprovado. No piloto bloquear qualquer endereço que não seja `rui.lima@fsbholding.com.br`, inclusive destinatário de envelope ou cabeçalho de cópia, em qualquer worker, disparo agendado, retry e reprocessamento. O worker relê versão, decisão, bloqueio administrativo e destino; reivindica a entrega sob lease, grava tentativa e transmite o artefato congelado. Estados PENDENTE, EM_ENVIO, ACEITO_SMTP, FALHA_CONFIRMADA e RESULTADO_INCERTO. Registrar o Message-ID e a resposta do transporte. Aceite do servidor não equivale a leitura/entrega na caixa do usuário. Se o processo cair depois de transmitir e antes de gravar o aceite, marcar incerto e reconciliar com logs do provedor antes de autorizar reenvio. Outbox e chave única não oferecem garantia de exatamente uma entrega externa via SMTP.

## 7. Observabilidade, segurança e operação

- **Processamento.** Timeline por batch/run, etapa, tentativa, agente, diário e data de edição. Volume recebido, selecionado, excluído, sintetizado, bloqueado e aprovado. Medir duração da fila, do processamento e da espera humana separadamente. Disponibilizar os achados da qualidade e a regra que motivou cada exclusão.
- **Uso e custo.** Cada chamada guarda provedor, modelo, versão do preço, ID do request quando disponível, run/conversa, agente, tokens de entrada/saída, cache quando reportado, duração, retry e erro. Chave de idempotência por tentativa e ID do provedor impede duplicação nos coletores. Orçar custo separadamente e rotular estimativas. Quando o provedor não informar usage, registrar desconhecido ou estimativa identificada. Cobrir embeddings separadamente. Conferir reconciliação por chamada → agente → diário → período.
- **Acessos e auditoria.** Login/logout, falhas, revogações, leitura/exportação de informação restrita, publicação de políticas, decisão e despacho. Correlação por `trace_id`, `run_id`, `user_id` e data. Minimizar identificação de rede conforme política, mascarar campos sensíveis, manter acesso à trilha separado de edição da política. Logs operacionais estruturados sem prompts completos, segredos ou anexos por padrão.
- **Operação.** Painel com profundidade e idade da fila, execuções presas, atraso do índice, taxa de falha por fonte, uso por agente, latência de revisão, entregas incertas. Alertas por limiar configurável, com dono e ação de recuperação. Health de processo separado de readiness das dependências. Limitar concorrência e tamanho de arquivos por adaptador. Tratar dados externos como conteúdo não confiável.
- **Recuperação.** Testar restauração de PostgreSQL e objetos e reconstrução do Qdrant em ambiente isolado. Em falha do broker, run e outbox permanecem consultáveis até republicação. Em falha do modelo, parar na etapa e preservar contadores. Em falha do PDF, expor diferença entre edição inexistente e erro de leitura. Em expiração acidental de material intermediário, usar snapshot da edição ou criar reprocessamento rastreável. Propor objetivos de recuperação após medir volume, janela de entrega e retenção com a operação.

## 8. Documentação da entrega no repositório

Manter este arquivo como referência de arquitetura da branch e `spec.md` como contrato funcional. A implementação deve entregar OpenAPI gerada pela aplicação, diagrama de dados coerente com as migrations, contratos dos eventos, catálogo de permissões, catálogo de checks/guardrails, runbook de aprovação/rejeição/SMTP incerto e instruções de instalação, backup, importação de regras, reindexação e homologação por data. Registrar em ADR qualquer mudança em serviço, fronteira de dados ou semântica de aprovação e atualizar o desenho no mesmo PR.

### Referências técnicas oficiais

- Ciclo de vida e implementação de interceptores em Python. [LangChain — Custom middleware](https://docs.langchain.com/oss/python/langchain/middleware/custom)
- Políticas e pontos de interceptação disponíveis. [LangChain — Guardrails](https://docs.langchain.com/oss/python/langchain/guardrails)
- Pausa durável, retomada e reexecução do nó. [LangGraph — Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- Checkpoints e threads. [LangGraph — Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- Idempotência, retry e reconhecimento de tarefas. [Celery — Tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html)
- Condições de recuperação por payload. [Qdrant — Filtering](https://qdrant.tech/documentation/search/filtering/)

Fixar dependências no lockfile do produto e exercitar os hooks do SDK efetivamente escolhido, inclusive as versões assíncronas, no teste integrado.
