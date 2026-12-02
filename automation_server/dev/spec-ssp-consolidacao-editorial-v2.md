# Correção da seleção e da consolidação do boletim SSP-SP

**Especificação para implementação no Codex · v2.0 · Edição de referência de 18/11/2026**

## 1. Resultado que a equipe precisa receber

Os três destaques de 18/11 descrevem decisões sobre adicionais durante licença de saúde. A nomeação de nove alunos-soldados aparece na sétima posição de Gabinete. A declaração de utilidade pública de uma área para futura base da PM Rodoviária em Piraju aparece apenas na última editoria. O assessor que lê somente o início do e-mail perde duas mudanças relevantes e lê três vezes uma pauta semelhante.

Corrigir a montagem do boletim diário em `automation_server/automations/ssp_sp/`. A unidade de leitura final será **a pauta**, que pode reunir várias publicações. Cada publicação conservará sua identidade, seus beneficiários, seu estágio e sua fonte. A seleção dos destaques ocorrerá depois que o módulo reunir e comparar as pautas de toda a edição.

Esta revisão detalha a consolidação global, o filtro de rotina e o destino editorial previstos em `espec-ssp.md` e `spec-complementar-ssp.md`. O escopo autorizado abrange a entrega do relatório SSP. Aplicação, outros diários, coleta, CSV compartilhado com consumidores, infraestrutura, agenda, dependências compartilhadas e configuração de envio ficam fora do conjunto de arquivos a editar. Os rótulos e estruturas abaixo descrevem comportamentos internos. O Codex deverá aproveitar os equivalentes que encontrar na versão atual do módulo.

## 2. Referência mensurável

Arquivo de comparação editorial: `Markdown colado(1).md`. Cada linha iniciada por hífen sob uma editoria conta como um item visível. O total inclui os três itens que já são agregados. Portanto, os 70 itens visíveis não informam quantos atos foram coletados.

| Editorias da edição de 18/11 | Itens visíveis |
|---|---:|
| Destaques do dia | 3 |
| Expulsões e processos | 3 |
| SSP – Gabinete | 16 |
| Polícia Civil | 25 |
| Polícia Militar | 12 |
| Polícia Técnico-Científica e Bombeiros | 2 |
| Outros órgãos e poderes | 9 |
| **Total** | **70** |

O maior resumo tem 407 caracteres após retirar os links. Todos já cabem no teto de 450 da especificação anterior. O ganho esperado nesta rodada vem de eliminar uma segunda exposição da mesma pauta e de retirar atos de rotina cujo efeito editorial não está demonstrado. A edição de 17/11 tinha 29 itens e serve como regressão adicional, sem definir uma meta diária de volume.

## 3. Onde o Codex deve intervir

| Responsabilidade | Ponto a localizar no checkout atual | Alteração |
|---|---|---|
| Classificação assistida por IA | Prompt SSP e função local que interpreta a resposta | Extrair objeto, estágio, público atingido, instituição, efeito e trechos de evidência para cada registro. Registrar a razão de inclusão ou exclusão. |
| Reunião dos lotes | Função que recebe os resultados classificados antes da montagem do e-mail | Construir uma única coleção para a edição. Conferir a cobertura de IDs, inclusive exclusões. Resolver repetições e formar pautas entre lotes e editorias provisórias. |
| Relevância e localização | Regras locais de negócio ou funções de relatório SSP | Aplicar a tabela de decisões da seção 6. Conservar órgão emissor como fonte. Atribuir editoria pelo fato publicado e pela instituição afetada. |
| Destaques e disciplina | Seleção do topo e cálculo dos agregados | Escolher pautas distintas. Reservar membros já individualizados e recalcular o agregado residual antes de gerar texto. |
| Entrega | Renderizador e chamada do relatório em `exec_diario_ssp.py`, ou equivalente | HTML e texto utilizam a mesma lista final e as mesmas referências. Prévia de teste com o transporte simulado. |

Localizar essas responsabilidades antes de editar. O primeiro código fornecido continha `prompt_ssp.txt`, `regras_negocio.py` e `exec_diario_ssp.py`. A saída de 18/11 não identifica quais funções ou arquivos novos o checkout já possui. Corrigir o fluxo chamado pelo ponto de entrada real. Se a classificação já estiver estruturada, estender apenas os campos que faltarem. Reutilizar a preparação em lotes e os validadores existentes.

## 4. Ordem obrigatória da montagem

1. **Reunir os candidatos da edição.** Para cada ID de entrada, receber uma decisão válida, inclusive quando o destino é exclusão. Resposta técnica incompleta segue o tratamento de erro existente.
2. **Identificar a publicação e sua origem.** Guardar referência ao ato, trecho de origem, órgão, caderno, página ou intervalo e link existente. Várias extrações do mesmo ato apontam para o mesmo registro de origem.
3. **Avaliar elegibilidade.** Identificar o fato novo para a assessoria. Aplicar o filtro de rotina e avaliar casos monitorados e riscos concretos antes de descartar qualquer candidato. Acompanhar também atos de fora da SSP com vínculo explícito.
4. **Consolidar a edição inteira.** Resolver extrações repetidas, relacionar atos distintos que formam uma pauta e escolher uma representação editorial por pauta. Registros enviados à IA em lotes diferentes participam da mesma consolidação.
5. **Definir destino e prioridade.** Selecionar os sensíveis fundamentados, depois até três destaques de pautas distintas e, por fim, o corpo por editoria. Um ou dois destaques são suficientes quando só houver uma ou duas pautas prioritárias.
6. **Fechar os agregados disciplinares e suas quantidades.** Excluir do residual os atos e, quando a unidade for processo, as respectivas chaves já individualizadas. Conservar todos os vínculos em memória para conferência.
7. **Renderizar e validar.** Conferir exclusividade de posição, títulos, links, contagens e fidelidade da redação. O renderer recebe pautas fechadas. Ele não decide identidade por semelhança entre frases.

### Identidade da publicação e identidade da pauta

| Situação | Evidência que autoriza a operação | Tratamento |
|---|---|---|
| Duas extrações da mesma publicação | Mesmo identificador oficial ou mesma origem inequívoca, incluindo trecho/posição quando não há ID oficial | Conservar um ato e unificar referências. Uma página inteira pode conter vários atos. |
| Atos diferentes sobre o mesmo fato jornalístico | Objeto, ação ou efeito compatíveis, com dados de instituição, edição, estágio e alcance suficientes para uma frase fiel | Manter cada ato como membro. Escrever uma pauta com os qualificadores e fontes necessários. |
| Mesmo tema amplo, mas benefícios, resultados ou turmas diferentes | Evidência de diferenças materiais ou de identidade incerta | Manter os atos distinguíveis. Escolher o assunto mais relevante para o topo. Consolidar no corpo somente o que admitir síntese fiel. |
| Um ato com dois fatos materialmente distintos | Dois trechos atribuíveis ao mesmo documento, com ações e efeitos próprios | Se ambos merecerem publicação, atribuir identidades de fato próprias. A página e o ato podem servir de fonte a ambos. |

Para implementar, manter uma representação suficiente para seguir **trecho de origem → ato → fato → pauta → posição**. Aproveitar IDs existentes. A ficha de uma pauta precisa identificar fatos membros, motivo editorial, editoria, prioridade, estágio, fontes e unidade de eventual quantidade. Nomes como `id_ato`, `id_fato`, `ids_membros` e `destino` são ilustrativos. Um resumo redigido pela IA pode variar entre execuções. Sua redação, o número da página e o rótulo “Decisão judicial” isoladamente não identificam um ato.

Para localizar possíveis pares, usar atributos que já existam ou possam ser comprovados nos registros atuais. Em cursos, comparar órgão, curso, turma ou edital, estágio e data. Em decisões, comparar benefício, efeito, fase, órgão e alcance. Em licitações, comparar edital, órgão, objeto, lote e etapa. Similaridade textual pode indicar pares para comparação. Divergência em campo decisivo exige preservar a distinção. Campo ausente significa desconhecido. Em especial, um benefício sem nome não deve herdar o ADPJ de outro ato.

## 5. Decisões editoriais que o código deve aplicar

**O que entra.** A síntese precisa responder o que mudou e para quem. São bons candidatos atos com efeito no efetivo, instalação ou ampliação de unidade, mudança de procedimento, decisão coletiva de alcance identificado e andamento material de caso acompanhado. Uma referência incidental à polícia, uma lista administrativa de presença ou uma frase genérica de finalidade não bastam.

**Rotina e exceções.** Reajuste por índice, conclusão ordinária de curso, retificação de período de afastamento, autorização de viagem e rito processual ordinário saem como notícias individuais. Considerar exceção quando a fonte documentar efeito concreto, como fechamento de uma unidade, alteração do atendimento, operação nova ou decisão relevante em caso monitorado. Registrar o motivo da exceção internamente. Um ato de fiscalização selecionado pela equipe, como o caso do IFSP no feedback original, continua elegível conforme seu contexto.

**Destino institucional.** Gabinete reúne decisões de política, gestão ou coordenação próprias do gabinete que interessem à assessoria. Um ato assinado pela SSP sobre nomeações da PM pode ser publicado em PM ou no topo. Cursos da Acadepol pertencem à Polícia Civil. Movimentação disciplinar entra no agregado, ou é individualizada quando justificado. Outros órgãos e poderes exige órgão identificado e relação concreta com segurança pública paulista. Manter no registro o emissor efetivo, mesmo se a pauta subir ao topo. Usar Governador e Casa Civil quando a origem e o objeto justificarem essa editoria.

**Sensibilidade.** Avaliar separadamente prisão temporária, prisão preventiva, condenação definitiva e cassação de proventos. Preservar o estágio de cada ato. Se a fonte mostrar consequência institucional adversa relevante, ou houver correspondência inequívoca com caso monitorado e razão concreta de acompanhamento, o item pode ocupar Pontos sensíveis. Registrar o trecho e a razão. Nas demais situações, aplicar o destino disciplinar, institucional ou a exclusão editorial adequada. A mera ocorrência da palavra “prisão” ou a coincidência de página não decide sensibilidade nem identidade. Se nenhum caso satisfizer o critério, omitir a seção.

**Ranking.** Comparar as pautas elegíveis de toda a edição pelo alcance documentado, alteração concreta no serviço/efetivo e urgência. Priorizar resultados de ampla repercussão institucional e expansão operacional pelas regras anteriores. Ordenar empates de forma estável. Para esta correção, adotar como regra editorial **no máximo uma posição de destaque para a mesma questão de fundo e o mesmo efeito**. Decisões distintas que mantêm o mesmo adicional em licença não ocupam as três posições, mesmo quando cada uma tem beneficiários diferentes. Efeitos substancialmente diferentes podem justificar pautas distintas. Avaliar então Piraju, nomeações e demais concorrentes pelo mérito. Não completar as três posições com assuntos fracos.

**Contagem disciplinar.** Contar processos apenas com chave inequívoca no grupo. Quando houver identidade incompleta, preferir o número de publicações distintas do grupo, como já previsto. Não somar os números narrados no Markdown. Ao individualizar uma publicação, reconstruir o residual a partir dos membros e, em grupos contados por processo, retirar o processo já apresentado individualmente e associar seus demais movimentos à mesma pauta. Calcular o total só depois dessa operação. Deduplicar destino e página dos links após o cálculo. Sem a lista de membros, os totais 24, 6 e 1 do exemplo não são auditáveis pelo Markdown.

**Texto.** Usar sujeito identificável, verbo que preserve a fase e objeto concreto. Excluir justificativas como “garantindo a continuidade do serviço” quando a publicação relata apenas reajuste. Dar preferência a uma ou duas frases, com o alvo de 280 e o limite de 450 caracteres previamente propostos, sem contar links. A classificação interna e a justificativa de exclusão ficam na memória de conferência. No e-mail entram o fato, as fontes e, apenas quando útil, o impacto específico no topo.

## 6. De-para da edição de 18/11

Os números da primeira coluna são **linhas do Markdown fornecido**, contando a linha do título como 1. Localizam os 70 itens para reprodução editorial. Na execução diária, usar os registros extraídos e suas fontes. Os exemplos são decisões de tratamento sujeitas às condições indicadas.

| Linhas | Caso observado | Tratamento esperado |
|---|---|---|
| 5–7, 24–26, 36–37, 48–49, 55, 57, 60 | Adicionais em licença de saúde em Destaques, Gabinete e PC | Reunir decisões comprovadamente compatíveis. Dar à questão no máximo um destaque. Identificar qual adicional é citado e preservar o alcance de cada decisão. Não somar beneficiários sobrepostos. Nos itens de adicional não identificado, usar o trecho do ato para decidir. |
| 17 | Adicional por tempo de serviço | Tratar como benefício distinto do ADPJ. Avaliar alcance e elegibilidade separadamente. Corrigir o rótulo apenas se o ato justificar. |
| 11–13 | Agregados PM, PC e Bombeiros | Reconstruir a lista de membros, expor unidade verificável e confrontar com os casos individuais das linhas 27–30 e 74–75. A página comum admite atos distintos. |
| 18–19, 38–47 | Convocação, inscrições e conclusão de cursos | Reencaminhar à PC quando elegíveis. Omitir listas ordinárias de concluintes. Para os dois anúncios das linhas 39 e 45, comparar edital/turma e estágio. Se forem da mesma oferta, produzir no máximo uma menção. A conclusão na linha 19 é outra etapa. |
| 20, 22, 32 | Retificação de afastamento, congresso e afastamento individual | Omitir a rotina de pessoal, ressalvada consequência concreta ou caso monitorado. No caso judicial, preservar as condições e o alcance se houver razão para inclusão. |
| 21 | Eleição de representantes para conselho estadual | Avaliar ato institucional pela convocação, público e prazo que a fonte informar. Eliminar a justificativa genérica sobre participação democrática. |
| 23 | Nomeação judicial de nove alunos-soldados | Preservar a ação de nomear e o número comprovado. Candidata ao topo ou à PM. Evitar inferir exercício ou aumento efetivo do contingente no dia. |
| 27–30, 74–75, 92 | Prisões cautelares, condenação, sindicância, audiência, recurso e proventos | Avaliar o estágio e a relevância de cada fato. Vincular os ritos comuns aos agregados. Se um caso for individualizado, retirar sua unidade do residual. A cassação de proventos requer avaliação própria. |
| 31, 58–59 | Tributação da Bonificação por Resultados | Tema distinto de adicional em licença. Se houver alcance editorial comprovado, reunir casos compatíveis, com beneficiários delimitados. Caso individual rotineiro pode sair. |
| 50–54, 56 | Leilão, reajustes, locações administrativas e locação de unidade | Excluir reajustes ordinários desprovidos de efeito novo no serviço. Verificar se a locação da unidade evidencia expansão, instalação ou alteração do atendimento. Prazo e valor não provam expansão. |
| 64–66 | Renovações de atas de registro de preços da PM | Conferir instrumentos, objetos e lotes. Se elegíveis, resumir o fato administrativo comum preservando diferenças materiais e fontes. Não somar quantidades entre atas sem prova nem converter renovação em compra executada. |
| 67, 73 | Impugnações referentes a tablets para aviação | Se confirmada identidade do edital, juntar as decisões numa pauta e preservar os dois efeitos distintos, inclusive quando se referirem a exigências diferentes. Não afirmar que houve aquisição. |
| 68–69 | Drones destinados a comandos diferentes | Preservar unidade e estágio de cada autorização. Síntese temática possível quando fiel. Não apresentar total entregue ou comprado. |
| 70–72, 79 | Plataforma de acessibilidade, câmeras, reforma e doação autorizada | Avaliar efeito material na unidade. Preferir alteração concreta de acesso ou serviço a inventários. Distinguir contratação, aviso, licitação e autorização de recebimento. |
| 80 | Seleção de guarda-vidas temporários homologada | Avaliar prioridade em Bombeiros ou no topo. Homologação não permite afirmar que candidatos já foram contratados. |
| 84–86 | Área para base em Piraju, convênios e deliberação sobre a Decradi | Piraju concorre ao topo pelo efeito territorial. Preservar a declaração de utilidade pública e a finalidade futura. Identificar o emissor dos convênios. Resumir a deliberação pelo efeito demonstrado. |
| 87–91 | Comissão legislativa, proposta de comissão, evento esportivo, Hortolândia e autos ambientais | Exigir proposição, ação e vínculo identificáveis. Requerimento sobre unidades policiais em Hortolândia é pauta possível como pedido de informações. Excluir evento esportivo quando houver apenas condição de solicitar apoio. Nos autos ambientais, exigir efeito editorial identificável. |

### Referência de redação para a prévia

Exemplo ilustrativo de três pautas candidatas à abertura, conforme os fatos descritos no boletim. A lista final e os vínculos dependem dos registros de origem.

- **Piraju.** Área em Piraju é declarada de utilidade pública para desapropriação destinada a uma futura base da PM Rodoviária.
- **Efetivo.** Nove alunos-soldados da PM são nomeados em cumprimento a decisões judiciais.
- **Adicional.** Decisão assegura a delegados abrangidos do DEINTER 9 a manutenção do ADPJ durante licença de saúde e o pagamento das diferenças.

Na prévia real, cada bullet recebe as fontes de seus membros. A frase sobre o DEINTER 9 só representa os beneficiários citados. Para cobrir outras decisões, a redação precisa identificar o alcance comprovado ou preservar os casos em pautas distintas fora do topo. A ordem acima é ilustrativa.

## 7. Testes que comprovam a correção

Usar o executor de testes já adotado no módulo. Simular resposta do modelo e transporte de e-mail para testar o caminho usado na geração cotidiana. Alimentar o teste com registros de origem identificados, distribuir casos equivalentes entre lotes e inspecionar o objeto final **e o boletim renderizado**. Um teste que começa com pautas já agrupadas não exercita a falha observada.

| ID | Cenário | Evidência de aprovação |
|---|---|---|
| V01 | Três decisões sobre a mesma questão de ADPJ, em lotes e editorias provisórias diferentes, mais nomeação e base de Piraju | Até uma posição no topo para a questão do ADPJ. As demais pautas elegíveis disputam as posições disponíveis. Reordenar lotes e entradas produz o mesmo conjunto e ordem final. |
| V02 | ADPJ, adicional por tempo e adicional indefinido | O resumo do ADPJ contém apenas fatos comprovados desse benefício. Diferenças de alcance preservadas. Benefício indefinido continua sem atribuição inventada. |
| V03 | Mesmo curso/mesma abertura com dois textos e mesma turma, conclusão do mesmo curso, mais outra turma na mesma página | Uma representação da abertura elegível. A conclusão é avaliada por estágio e a segunda turma preserva identidade. Todas as fontes ficam rastreáveis. |
| V04 | Assinatura da SSP em ato de nomeação PM, curso da Acadepol e política própria do gabinete | Nomeação na PM ou no topo, curso elegível na PC e política institucional na editoria apropriada. Uma única posição final por fato. |
| V05 | Reajuste indexado, autorização de viagem e evento condicionado a apoio da PM, junto de instalação de unidade e mudança de atendimento comprovada | Rotinas sem efeito saem. As mudanças concretas permanecem elegíveis. O número de fatos efetivamente mantidos é explicado pelas decisões. |
| V06 | Quatro publicações de PM, duas do processo A, uma do B e uma do C. A é individualizado | Pauta individual de A conserva as duas fontes. Agregado residual de dois processos, B e C. Nenhum ID presente nos dois destinos. |
| V07 | Mesmo cenário, mas identificador de C desconhecido | Residual descrito por duas publicações distintas. Se compartilharem uma página, o leitor vê um link. A quantidade continua dois. |
| V08 | Prisão temporária e condenação definitiva, na mesma página, em processos distintos. Só a condenação tem vínculo comprovado com caso acompanhado e necessidade de atenção | Preservar os dois estágios. Só a condenação vai ao bloco sensível nesse cenário. Em variante sem risco concreto, seção sensível omitida. |
| V09 | Duas decisões com efeitos diferentes sobre o mesmo edital, duas atas de objetos diferentes e um ato sem identificador | Mesmo edital pode gerar uma pauta com ambos os efeitos. Atas distintas preservam seus objetos. Nenhuma fusão ou soma baseada só em página ou nome abreviado. |
| V10 | Uma publicação extraída duas vezes e duas publicações distintas na mesma página | Dupla extração representa um ato. Os atos distintos mantêm identidades diferentes. Validar com posições/trechos ou IDs, mesmo com a mesma URL. |
| V11 | Nomeação, declaração de utilidade pública, seleção homologada e requerimento legislativo | Nos resumos, os verbos preservam respectivamente nomeação, declaração, homologação e pedido de informação. Nenhum anúncio de posse, inauguração, contratação ou obra aprovada. |
| V12 | Item promovido ao topo e uma minuta com “garantindo a continuidade do serviço” sem efeito comprovado | Item promovido aparece uma vez. A justificativa genérica sai. HTML e texto exibem os mesmos fatos, contagens e fontes válidas da entrada. |
| V13 | Corpus de 17/11 | Continuam válidos o concurso de 2.200 cargos à frente do curso de 25 vagas, o teste de sensibilidade da compra forense, a consolidação das advertências elegíveis e a distinção entre quantidade de convênios e de municípios. |
| V14 | Lote faltante, resposta com ID desconhecido e execução do caminho normal em simulação | O módulo preserva seu tratamento de falha e não gera edição completa a partir de cobertura parcial. O teste verifica o objeto que chegaria ao transporte. |

Os testes precisam falhar se forem retiradas a consolidação entre lotes, a reserva dos membros promovidos ou a comparação do estágio. Nas fixtures, usar variação de palavras, IDs, ordem e páginas para impedir que um ajuste limitado a “Piraju”, “ADPJ” ou à data da edição passe como regra geral.

## 8. Conferência que deve acompanhar a entrega do Codex

1. **Prévia antes e depois.** Reprocessar o mesmo conjunto de candidatos disponível para 18/11, com o envio simulado. Apresentar quantidade de bullets por editoria, assuntos distintos no topo e itens retirados por rotina, absorvidos em outra pauta ou reclassificados. Descrever a base de cada contagem. A redução esperada decorre das decisões da seção 6. Não usar corte após o enésimo item como forma de passar no teste.
2. **Tabela de rastreio para homologação.** Produzir, na execução de teste, uma linha por fato com ID, fonte, decisão, motivo, pauta final e posição. Para agregados, incluir membros, unidade e contagem residual. Usar essa tabela para conferir que todo fato elegível tem destino e toda exclusão tem motivo. Links repetidos são permitidos quando a página contém fatos diferentes.
3. **Diferença de cobertura.** Se só estiver disponível o Markdown de 18/11, reproduzir os defeitos visíveis como testes editoriais e usar fixtures identificadas para contagens e proveniência. Informar separadamente quais verificações dependeram de dados simulados e quais foram feitas com registros da edição. Um Markdown com “24 publicações” não permite reconstruir seus 24 membros.
4. **Verificação de escopo.** Identificar funções efetivamente alteradas, comando executado, testes aprovados ou pendentes e caminhos modificados por esta implementação. Preservar alterações preexistentes da equipe. Conferir que o diff desta correção se limita à pasta SSP.
5. **Critério de aceite editorial.** Na edição de referência, o mesmo tema de adicional ocupa no máximo uma posição no topo. Ofertas repetidas de uma mesma turma não reaparecem. O Gabinete tem decisões institucionais pertinentes. Reajustes ordinários e autorizações sem efeito material deixam de ocupar bullets próprios. Casos individuais e agregados têm membros e contagens reconciliados. Estágios jurídicos e administrativos permanecem fiéis às fontes.
