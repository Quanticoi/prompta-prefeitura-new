import React, { useEffect, useState } from "react";
type Evidence = {
  artifact?: string;
  page?: number;
  publication?: string;
  code?: string;
  term?: string;
  revision?: number;
  policy?: string;
  error?: string;
};
type Step = {
  id: number;
  actor: string;
  step: string;
  code: string;
  attempt: number;
  inputs: unknown[];
  outputs: unknown[];
  output_count: number;
  evidence: Evidence[];
  started: string;
  ended: string | null;
  version: number;
  agent_version: string;
};
export type Trail = {
  run: string;
  journal: string;
  edition: string;
  status: string;
  created: string;
  trigger_type: string | null;
  failure: string | null;
  processing_seconds: number | null;
  steps: Step[];
  calls: {
    agent: string;
    model: string;
    input_tokens: number | null;
    output_tokens: number | null;
    result: string;
    started: string;
    ended: string | null;
  }[];
  decisions: {
    version: number;
    decision: string;
    name: string;
    decided: string;
  }[];
};
const phases: Record<string, string> = {
  extracao: "Extrair a edição e guardar as fontes",
  palavras_chave: "Selecionar publicações por palavras-chave",
  catalogacao: "Indexar os trechos no OpenSearch",
  leitura_trechos: "Recuperar os trechos liberados para redação",
  geracao: "Gerar o boletim",
  conferencia: "Validar fontes e cobertura",
  salvamento: "Salvar o resultado para revisão",
};
const activeStates = [
  "SOLICITADO",
  "COLETANDO",
  "FILTRANDO",
  "CATALOGANDO",
  "REDIGINDO",
  "VALIDANDO",
];
const stateLabels: Record<string, string> = {
  SOLICITADO: "Na fila",
  COLETANDO: "Em coleta",
  FILTRANDO: "Selecionando publicações",
  CATALOGANDO: "Catalogando trechos",
  REDIGINDO: "Em redação",
  VALIDANDO: "Em validação",
  EM_REVISAO: "Aguardando revisão",
  APROVADO: "Aprovado",
  REJEITADO: "Rejeitado",
  CONCLUIDO: "Concluído",
  EM_ANDAMENTO: "Em andamento",
  INTERROMPIDA: "Interrompida",
  SEM_EDICAO: "Sem edição",
  SEM_PAUTA: "Sem pauta",
  BLOQUEADO_QUALIDADE: "Bloqueado na validação",
  FALHA_TECNICA: "Falha técnica",
};
function duration(seconds: number) {
  if (seconds >= 0 && seconds < 1) return Math.round(seconds * 1000) + " ms";
  const s = Math.max(0, Math.floor(seconds));
  return s < 60 ? s + " s" : Math.floor(s / 60) + " min " + (s % 60) + " s";
}
export function RunMonitor({
  id,
  name,
  api,
}: {
  id: string;
  name: string;
  api: <T>(path: string) => Promise<T>;
}) {
  const [trail, setTrail] = useState<Trail | null>(null);
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    let live = true;
    let timer: number;
    async function refresh() {
      let delay = 2500;
      try {
        const next = await api<Trail>(
          "/runs/" + id + "/agent-steps?compact=" + !expanded,
        );
        if (!live) return;
        setTrail(next);
        setError("");
        if (!activeStates.includes(next.status)) delay = 12000;
      } catch (e) {
        if (live) setError((e as Error).message);
      } finally {
        if (live) timer = window.setTimeout(refresh, delay);
      }
    }
    refresh();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [id, api, expanded]);
  return (
    <section className="run-monitor">
      <h2>{name}</h2>
      {error && <p role="alert">{error}</p>}
      {trail ? (
        <AgentTrail trail={trail} expanded={expanded} onExpand={setExpanded} />
      ) : (
        !error && <p role="status">Carregando etapas…</p>
      )}
    </section>
  );
}
function AgentTrail({
  trail,
  expanded,
  onExpand,
}: {
  trail: Trail;
  expanded: boolean;
  onExpand: (value: boolean) => void;
}) {
  const steps = trail.steps.filter((s) => phases[s.step]);
  const technical = trail.steps.filter(
    (s) => !phases[s.step] || s.step === "catalogacao",
  );
  return (
    <>
      <p>
        Edição {trail.edition.split("-").reverse().join("/")} ·{" "}
        {stateLabels[trail.status] ?? trail.status}
        {trail.trigger_type &&
          " · " + (trail.trigger_type === "agenda" ? "Agendada" : "Manual")}
        {" · "}Solicitada em {new Date(trail.created).toLocaleString("pt-BR")}
      </p>
      {trail.processing_seconds != null && (
        <p>
          Tempo de processamento <b>{duration(trail.processing_seconds)}</b>
        </p>
      )}
      {trail.failure && <p role="alert">{trail.failure}</p>}
      {!steps.length && (
        <p>
          {trail.status === "SOLICITADO"
            ? "Na fila. Aguardando a coleta."
            : !trail.steps.length
              ? "Esta execução ainda não tem etapas registradas."
              : "Consulte os registros disponíveis nos detalhes técnicos."}
        </p>
      )}
      <ol className="run-phases">
        {steps.map((s) => (
          <li key={s.id} data-active={s.code === "EM_ANDAMENTO"}>
            <strong>{phases[s.step]}</strong>
            <span>
              {s.actor} · {stateLabels[s.code] ?? s.code} · tentativa{" "}
              {s.attempt} · v{s.version}
            </span>
            <small>
              {new Date(s.started).toLocaleTimeString("pt-BR")} ·{" "}
              {s.code === "INTERROMPIDA"
                ? "fim não registrado"
                : duration(
                    ((s.ended ? Date.parse(s.ended) : Date.now()) -
                      Date.parse(s.started)) /
                      1000,
                  )}
              {s.step === "catalogacao" &&
                s.ended &&
                s.code === "CONCLUIDO" &&
                " · " + s.output_count + " trechos"}
            </small>
          </li>
        ))}
      </ol>
      {trail.calls
        .filter((c) => !c.ended && activeStates.includes(trail.status))
        .map((c, i) => (
          <p key={i}>
            <b>{c.agent}</b> · {c.model} · {c.ended ? c.result : "em andamento"}{" "}
            ·{" "}
            {duration(
              ((c.ended ? Date.parse(c.ended) : Date.now()) -
                Date.parse(c.started)) /
                1000,
            )}
          </p>
        ))}
      <details open={expanded} onToggle={(e) => onExpand(e.currentTarget.open)}>
        <summary>Atuação dos agentes e detalhes técnicos</summary>
        {expanded &&
          technical.map((s) => (
            <details key={s.id}>
              <summary>
                {s.actor} · {s.code} · tentativa {s.attempt} · v{s.version}
              </summary>
              <p>
                {new Date(s.started).toLocaleString("pt-BR")} ·{" "}
                {s.ended &&
                  Math.max(0, Date.parse(s.ended) - Date.parse(s.started)) +
                    " ms"}{" "}
                · {s.step} · agente v{s.agent_version}
              </p>
              {s.code === "RESTRICOES_APLICADAS" && (
                <p>
                  {s.inputs.length - s.outputs.length} de {s.inputs.length}{" "}
                  candidatos retidos por restrição editorial. Consulte a regra e
                  a fonte abaixo.
                </p>
              )}
              {s.code === "SEM_CANDIDATOS" && (
                <p>
                  A redação foi pulada porque nenhum candidato estava elegível.
                </p>
              )}
              {s.code === "CORRIGIR_COBERTURA" && (
                <p>
                  A cobertura das referências divergiu do lote recebido. O
                  redator recebeu um pedido de correção.
                </p>
              )}
              <p>
                Entrada ({s.inputs.length}) ·{" "}
                {s.inputs
                  .map((x) =>
                    typeof x === "object" ? JSON.stringify(x) : String(x),
                  )
                  .join(", ")}
              </p>
              <p>
                Saída ({s.outputs.length}) ·{" "}
                {s.outputs
                  .map((x) =>
                    typeof x === "object" ? JSON.stringify(x) : String(x),
                  )
                  .join(", ")}
              </p>
              {s.evidence.map((e, i) => (
                <p key={i}>
                  {[
                    e.code,
                    e.term,
                    e.revision && "v" + e.revision,
                    e.publication,
                    e.policy,
                    e.error,
                  ]
                    .filter(Boolean)
                    .join(" · ")}{" "}
                  {e.artifact && (
                    <a
                      target="_blank"
                      rel="noreferrer"
                      href={
                        "/api/v1/runs/" +
                        trail.run +
                        "/artifacts/" +
                        e.artifact +
                        (e.page ? "#page=" + e.page : "")
                      }
                    >
                      Fonte {e.page ? "· p. " + e.page : ""}
                    </a>
                  )}
                </p>
              ))}
            </details>
          ))}
        {trail.calls.map((c, i) => (
          <p key={i}>
            {c.agent} · {c.model} · {c.result} · tokens de entrada{" "}
            {c.input_tokens ?? "indisponíveis"} · saída{" "}
            {c.output_tokens ?? "indisponíveis"}
          </p>
        ))}
        {trail.decisions.map((d) => (
          <p key={d.version}>
            Decisão humana · {d.name} · {d.decision} · v{d.version} ·{" "}
            {new Date(d.decided).toLocaleString("pt-BR")}
          </p>
        ))}
      </details>
    </>
  );
}
