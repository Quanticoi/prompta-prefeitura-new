# Guardrails Editoriais

Sistema de curadoria automática das respostas geradas pela IA em todos os diários oficiais.

---

## Arquivos criados

| Arquivo | Papel |
|---|---|
| `config/guardrails.yml` | **Fonte da verdade.** Onde se definem todas as regras de negócio editoriais. |
| `core/guardrails.py` | Utilitário Python que carrega o YAML e expõe a função `aplicar_guardrails(texto)`. |

---

## Como funciona

```
Gemini gera resposta
        ↓
aplicar_guardrails(texto)   ← carrega regras do guardrails.yml
        ↓
Texto curado segue para o e-mail
```

A função `aplicar_guardrails` é chamada **imediatamente após** o `generate_content` bem-sucedido em cada script, antes de qualquer uso do texto (envio de e-mail, exibição, etc.).

---

## Scripts que aplicam os guardrails

Todos os diários estão cobertos:

- `automations/prefeitura/exec_diario_pref.py`
- `automations/prefeitura_teste/exec_diario_pref_teste.py`
- `automations/diario_uniao/exec_diario_uniao.py`
- `automations/dou_seta/exec_diario_douseta.py`
- `automations/governo_rj/exec_diario_govrj.py`
- `automations/governo_sp/exec_diario_govsp.py`
- `automations/saquarema/exec_diario_saquarema.py`

---

## Estrutura do `guardrails.yml`

```yaml
rules:
  - id: identificador_unico
    description: Descrição da regra.
    type: forbidden_terms          # tipo de regra (ver abaixo)
    terms:
      - termo1
      - termo2
    replacement: "[substituto]"    # o que aparece no lugar
    prompt_instruction: >          # instrução para futuro uso no prompt
      Texto de instrução...
```

### Tipos de regra disponíveis

| `type` | Comportamento |
|---|---|
| `forbidden_terms` | Substitui qualquer ocorrência dos termos listados pelo valor de `replacement`. |

---

## Regras ativas

### `sem_milionario_bilionario`

**Motivação:** Nunca usar termos vagos de grandeza. O texto deve sempre expressar valores monetários de forma absoluta e precisa.

**Termos bloqueados:** milionário, milionária, milionários, milionárias, bilionário, bilionária, bilionários, bilionárias

**Substituição:** `[especificar valor absoluto]`

**Exemplos:**
- ❌ `contrato milionário` → ✅ `contrato [especificar valor absoluto]`
- ❌ `investimento bilionário` → ✅ `investimento [especificar valor absoluto]`

---

## Como adicionar uma nova regra

1. Abra `config/guardrails.yml`
2. Adicione um novo item à lista `rules` seguindo o padrão acima
3. Nenhuma outra alteração é necessária — o utilitário carrega o YAML dinamicamente a cada execução

---

## Log de execução

Sempre que um guardrail é acionado, o script imprime no console:

```
[GUARDRAIL] Regra 'sem_milionario_bilionario': substituído 'milionário' → '[especificar valor absoluto]'
```
