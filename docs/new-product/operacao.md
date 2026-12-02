# Operação dos boletins de diários oficiais

Todo boletim precisa de aprovação individual. Na homologação, somente **rui.lima@fsbholding.com.br** pode receber, com Cc e Bcc vazios. Na operação normal, cadastre as contas em **Usuários** e atribua o papel e os diários. Cada conta ativa com a permissão `history.read` recebe os boletins aprovados dos seus diários. O root possui escopo global. A prévia congela a lista e o worker verifica novamente as permissões antes do envio. Novos cadastros passam a integrar as próximas prévias.

A instalação padrão usa `PRODUCT_RUN_MODE=homologacao` e captura local no Mailpit. Para uma instalação de operação normal configure `PRODUCT_RUN_MODE=producao` no Compose do produto. O transporte é configurado separadamente. A sobreposição da rodada de homologação com fontes reais fixa o modo de teste. As listas comerciais legadas servem de referência administrativa.

## Restrições de pauta e atuação dos agentes

Na revisão, abra **Reportar tema**, selecione a pauta e identifique o tema na orientação. Também é possível propor diretamente em **Restrições de pauta**. Pessoas com `topic.propose` podem registrar propostas no seu escopo. A proposta só entra em vigor quando um responsável com `topic.manage` confirmar as expressões, a categoria, a vigência e o motivo. Um término em branco mantém a suspensão até liberação. O histórico de alterações preserva as revisões anteriores.

O NLP retira correspondências confirmadas antes da redação. Uma correspondência incerta exige avaliação humana. A aprovação e o despacho reconferem as regras vigentes, inclusive ao processar edições antigas. Após uma liberação, use **Reprocessar edição** para gerar um novo resultado. Ao solicitar um lote, o painel abre o acompanhamento. Se houver vários diários, selecione o que deseja acompanhar. Em **Processamentos**, abra uma execução manual ou agendada para consultar as etapas, os agentes e a duração. Expanda **Atuação dos agentes e detalhes técnicos** para conferir as evidências. Execuções anteriores à instrumentação mostram os registros disponíveis.

O roteiro `exec -T source python /test/verify_topics.py` no Compose de testes usa PostgreSQL descartável e SMTP em memória. Ele valida a proposta por leitor, decisão do administrador, alias, categoria, paráfrase inconclusiva, ato com assuntos distintos, bloqueio entre aprovação e despacho, liberação com reprocessamento e permanência da trilha após a limpeza dos candidatos. Também exercita o cadastro pela API usada no painel e a revogação de acesso antes do envio. A rodada com fontes reais continua em homologação.

## Instalação

Na raiz do repositório, com Docker Compose, defina `PRODUCT_DB_PASSWORD`, `PRODUCT_BROKER_PASSWORD` e `PRODUCT_STORAGE_PASSWORD` em um arquivo de ambiente privado. Para as duas primeiras senhas, use valores aleatórios alfanuméricos, pois entram nas URLs de conexão. Para coleta federal e redação real, forneça `INLABS_USER`, `INLABS_PASSWORD` e `GEMINI_API_KEY`. O Compose distribui as credenciais aos serviços que as utilizam. Preserve o arquivo fora do controle de versão.

```powershell
$arquivoAmbiente = Read-Host "Caminho do arquivo de ambiente privado"
$projeto = "prompta-homologacao"
$compose = @("compose","-p",$projeto,"--env-file",$arquivoAmbiente,"-f","automation_server/deployment/compose.yml")
docker @compose up -d --build
docker @compose exec api python -m prompta inventory
```

O procedimento de primeiro acesso está no [guia do root](../../automation_server/dev/acesso-root.md). O console padrão fica em `http://localhost:18091`, a captura em `http://localhost:18025`, a documentação HTTP em `/api/docs` e o contrato em `/api/openapi.json`. Para uma instalação compartilhada use HTTPS no proxy de entrada. A aplicação usa cookie Secure e exige o token CSRF nas operações autenticadas que alteram dados.

A instância local com as fontes reais desta rodada usa o projeto `prompta-product-live`, painel em `http://localhost:18092` e captura em `http://localhost:18026`. A instância de fixture usa outras filas, banco, índice, objetos e caixa de captura.

## Fluxo de trabalho

Em **Configurações → Agendamentos**, selecione o diário, ligue ou pause a automação e escolha o fuso, os dias e os horários. **Salvar e sincronizar** aplica a alteração. A tela confirma quando o agendador lê a versão. **Importar horários do workflow** carrega os horários da instalação para conferir antes de salvar.

1. Em **Configurações → Políticas**, escolha o perfil, ajuste o rascunho, simule a seleção e publique a versão. Reutilizar uma política anterior cria outro rascunho. A execução guarda a versão utilizada. A importação inicial preserva as linhas dos oito CSVs com o checksum de cada arquivo.
2. Solicite um lote, informe a data da edição em São Paulo e marque os diários. A API exige `Idempotency-Key`. Repetir a mesma solicitação com a mesma chave recupera o lote. Reprocessar cria uma execução vinculada. A agenda importada começa desativada. Sua ativação por diário agenda o processamento e continua exigindo revisão antes da entrega.
3. Acompanhe cada diário até a revisão ou até o registro do motivo de interrupção. O manifesto identifica a edição efetiva, os arquivos e os atos. Confirme as fontes e o parecer de qualidade. Uma falha de acesso ao portal requer nova coleta da edição solicitada.
4. Na revisão, confira assunto, remetente, destino, texto, HTML e evidências. Aprovar registra usuário, data, versão e hash. Rejeitar exige justificativa. A correção gera outra prévia com hash próprio. A indexação e a entrega possuem registros separados.
5. Consulte o andamento da entrega no detalhe da execução. `ACEITO_SMTP` indica que o servidor aceitou a mensagem. Em `RESULTADO_INCERTO`, procure o Message-ID no transporte e confronte com o recibo e a auditoria. Essa condição suspende repetição automática. É possível suspender o worker de entrega configurando `PRODUCT_DELIVERY_PAUSED=true` e recriando o serviço.

## Arquitetura operacional

O Nginx serve o console React e encaminha a API para o FastAPI. PostgreSQL guarda a fila durável de eventos a publicar, as regras, os relatórios e os checkpoints LangGraph. O publicador encaminha as tarefas ao RabbitMQ. Os consumidores Celery de coleta, redação, retomada, entrega e indexação leem o estado vigente no banco. A espera pelo revisor libera o consumidor. MinIO preserva os documentos por SHA-256. Qdrant indexa as pautas aprovadas. As conversas expiram depois de 24 horas. Os candidatos intermediários aprovados podem ser limpos após 72 horas se os registros de entrega e indexação estiverem resolvidos.

```mermaid
erDiagram
    journals ||--o{ policies : possui
    journals ||--o{ runs : identifica
    batches ||--|{ runs : agrupa
    runs ||--o{ reports : produz
    runs ||--o{ outbox : agenda
    runs ||--o{ events : registra
    runs ||--o{ agent_steps : registra
    journals ||--o{ topic_requests : recebe
    topic_requests ||--|{ topic_revisions : versiona
    runs ||--o{ model_calls : mede
    roles ||--o{ users : autoriza
    users ||--o{ conversations : consulta
    conversations ||--o{ messages : guarda
```

Cada evento identifica a ação, horário e, conforme o caso, ator, diário, execução e detalhe JSON. O histórico associa decisões ao hash da versão. A outbox identifica trabalho por execução, versão e tópico. A recuperação relê essa chave antes de produzir efeitos. O índice é reconstruível com `docker @compose exec api python -m prompta reindex`. Esse comando enfileira somente indexação de versões aprovadas vigentes.

| Papel inicial | Permissões |
|---|---|
| Leitor | Consultar histórico e conversa no escopo atribuído |
| Admin | Consultar e iniciar execuções, configurar políticas, revisar e consultar histórico no escopo atribuído |
| Root | Permissões anteriores, auditoria, contas, papéis e controles globais |

Os checks incluem edição efetiva, origem autorizada, cobertura das referências, limites publicados de entrada e quantidade de chamadas, mascaramento, versão, hash, envelope e escopo. As métricas armazenam os tokens informados pelo provedor e distinguem valores ausentes. Para habilitar estimativas, configure `PRODUCT_MODEL_PRICES` como objeto JSON indexado pelo nome do modelo, com `version`, `input_usd_per_million` e `output_usd_per_million` para cada tarifa. [Schema físico](../../automation_server/src/prompta/schema.sql) · [Contratos HTTP e auditoria](../../automation_server/src/prompta/api.py) · [Serviços Compose](../../automation_server/deployment/compose.yml)

## Backup, migração e reversão

Para uma cópia consistente, suspenda a entrada de requisições e os consumidores, aguarde o término de trabalhos em andamento e registre a hora de corte. Faça um dump PostgreSQL em formato custom incluindo todos os schemas, inclusive os checkpoints. Copie o dump como arquivo binário e preserve o bucket `edicoes` na mesma janela, usando uma cópia independente, por exemplo com `mc mirror` para um destino de backup novo. Guarde o manifesto, a configuração privada e as versões das imagens junto ao inventário da cópia. Preserve também um snapshot do índice OpenSearch `prompta-trechos-v1` na mesma janela. Ele conserva trechos de edições cujos candidatos temporários já foram limpos. O índice vetorial de pautas aprovadas no Qdrant pode ser reconstruído.

```powershell
docker @compose exec -T postgres pg_dump -U product -d product -Fc -f /tmp/prompta-backup.dump
docker @compose cp postgres:/tmp/prompta-backup.dump ./prompta-backup.dump
```

Restaure em projeto e volumes novos. Reponha o dump com `pg_restore --exit-on-error` em banco vazio e recupere os objetos. Verifique os SHA-256 dos arquivos apontados pelos manifestos antes de liberar a revisão. Para migrar o legado, restaure as cinco tabelas originais no schema `public` de uma cópia, execute `python -m prompta migrate` e depois `python -m prompta import-legacy` nessa cópia. O importador mostra contagens por entidade. Na restauração ensaiada foram mapeadas 4 execuções, 8 agendas, 46 destinatários, 8 seeds e 1 usuário. A segunda importação inseriu zero registros. Usuários importados requerem reativação e definição de acesso.

Antes de trocar o ambiente, reconcilie contagens, confira os documentos, teste o console e mantenha um único agendador ativo. Para reverter uma troca, pause o consumidor de entrega e a agenda, preserve os registros posteriores à cópia e retorne o tráfego à versão validada. Confirme o bloqueio de envio direto em toda versão candidata antes da ativação. A troca em produção e a restauração conjunta de banco e objetos do produto continuam pendentes de homologação.

## Edição real de 27/11/2026

O lote inicial foi `4c114131-f8a1-4436-bbc8-829317b58c72`. A tabela resume o último resultado observado por diário, incluindo reprocessamentos na mesma data. A rodada terminou com zero aprovações e zero entregas.

| Diário | Resultado | Evidência ou impedimento |
|---|---|---|
| Saquarema | Em revisão | 11 atos, 5 candidatos e 5 pautas com fontes |
| Governo do RJ | Bloqueado pela qualidade | 332 atos e 251 candidatos. A redação deixou referências ausentes ou duplicadas após as correções |
| SSP-SP | Bloqueado pelo orçamento publicado | 3.932 publicações, 620 candidatos, 305 lotes de redação para o limite de 100 chamadas |
| Governo de SP | Bloqueado pelo orçamento publicado | 3.932 publicações, 1.797 candidatos, 609 lotes para o mesmo limite |
| Governo Federal | Falha de coleta | O INLABS exibia manutenção e o endpoint de autenticação estava indisponível |
| DOU SETA | Falha de coleta | A mesma indisponibilidade do INLABS atingiu o perfil SETA |
| Prefeitura de SP | Falha de coleta | Acesso ao portal recusado e arquivo datado do ARQUIP retornou HTTP 404 |
| Prefeitura de SP, teste | Falha de coleta | O perfil de teste consultou a mesma edição e registrou falha própria |

Para reproduzir o ensaio automatizado, use um projeto exclusivo com o Compose do produto e a sobreposição `automation_server/tests/new_product/compose.test.yml`. Depois de `up -d --build`, execute `exec -T source python /test/acceptance.py` nesse projeto. O teste verifica a URL de fixture de cada documento antes de simular decisões humanas. A fonte e o modelo são simulados. API, persistência, broker, consumidores, índice e captura são reais. Para a rodada com fonte e modelo reais, a sobreposição `compose.live.yml` disponibiliza o roteiro em `api`. O modo `python /test/acceptance.py --live` encerra antes de qualquer decisão. Reexecutá-lo gera um novo lote e pode consumir a cota do modelo.

O ensaio de recuperação interrompeu os consumidores, o publicador e o RabbitMQ com oito relatórios em revisão. A API persistiu as decisões durante a interrupção. Depois da retomada foram capturadas sete mensagens das primeiras versões e uma da versão corrigida, aprovada separadamente. Cada envelope tinha somente o endereço autorizado. O lote de fixture foi `f745021e-ebc7-4700-848a-7542d3c8185b`. A desconexão no fim do SMTP foi simulada em teste unitário.

O ensaio do console no Chromium autenticou um administrador restrito, simulou uma regra, publicou a alteração e restaurou a política anterior em uma nova versão. A navegação foi conferida em 360, 768 e 1440 px. No projeto de testes, execute `--profile ui-test run --rm --build browser` com os dois arquivos Compose para repetir essa verificação.
