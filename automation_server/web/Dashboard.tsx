import React from "react";
import {
  Activity,
  ArrowRight,
  CalendarClock,
  Clock3,
  LibraryBig,
  Play,
  ScanText,
} from "lucide-react";

type Journal = { id: string; name: string; scheduled?: boolean };
type Run = {
  id: string;
  journal: string;
  edition: string;
  status: string;
  created?: string;
};
const active = [
  "SOLICITADO",
  "COLETANDO",
  "FILTRANDO",
  "CATALOGANDO",
  "REDIGINDO",
  "VALIDANDO",
];
const statuses: Record<string, string> = {
  EM_REVISAO: "Em revisão",
  APROVADO: "Aprovado",
  REJEITADO: "Rejeitado",
  FALHA_TECNICA: "Falha técnica",
  SEM_PAUTA: "Sem pauta",
  SEM_EDICAO: "Sem edição",
  BLOQUEADO_QUALIDADE: "Bloqueado na validação",
  SOLICITADO: "Na fila",
};
export function Dashboard({
  journals,
  recent,
  states,
  permissions,
  reviewCount,
  open,
  watch,
  configure,
}: {
  journals: Journal[];
  recent: Run[];
  states: { status: string; count: number }[] | null;
  permissions: string[];
  reviewCount: number | null;
  open: (page: string) => void;
  watch: (r: Run) => void;
  configure: (journal: string) => void;
}) {
  const can = (p: string) => permissions.includes(p);
  const heroPage = can("review.decide")
    ? "Mesa de aprovação"
    : can("history.read")
      ? "Histórico"
      : can("runs.read")
        ? "Processamentos"
        : null;
  return (
    <div className="dashboard">
      {heroPage && (
        <section className="editorial-hero">
          <div>
            <span className="overline">
              <ScanText size={16} />{" "}
              {heroPage === "Mesa de aprovação"
                ? "Revisão editorial"
                : "Diários oficiais"}
            </span>
            <h2>
              {heroPage === "Mesa de aprovação"
                ? "Mesa de aprovação"
                : heroPage === "Histórico"
                  ? "Arquivo de boletins"
                  : "Acompanhar edições"}
            </h2>
            <p>
              {heroPage === "Mesa de aprovação"
                ? reviewCount === null
                  ? "Consultando a fila de revisão…"
                  : reviewCount === 0
                    ? "Sua fila de revisão está em dia."
                    : reviewCount === 1
                      ? "Uma edição aguarda sua revisão."
                      : reviewCount + " edições aguardam sua revisão."
                : heroPage === "Histórico"
                  ? "Consulte os boletins aprovados dos seus diários."
                  : "Veja as etapas e os resultados de cada execução."}
            </p>
            <button onClick={() => open(heroPage)}>
              {heroPage === "Mesa de aprovação"
                ? "Abrir fila de revisão"
                : heroPage === "Histórico"
                  ? "Consultar boletins"
                  : "Ver processamentos"}{" "}
              <ArrowRight size={16} />
            </button>
          </div>
        </section>
      )}
      <div className="metrics">
        <div>
          <LibraryBig />
          <span>Diários no seu escopo</span>
          <strong>{journals.length}</strong>
        </div>
        <div>
          <CalendarClock />
          <span>Automações ativas</span>
          <strong>{journals.filter((j) => j.scheduled).length}</strong>
        </div>
        {can("runs.read") && (
          <div>
            <Activity />
            <span>Em processamento</span>
            <strong>
              {states
                ? states
                    .filter((s) => active.includes(s.status))
                    .reduce((n, s) => n + s.count, 0)
                : "—"}
            </strong>
          </div>
        )}
      </div>
      <div className="board-lower">
        {can("runs.read") && (
          <section>
            <div className="section-head">
              <h2>Processamentos recentes</h2>
              <button
                className="text-action"
                onClick={() => open("Processamentos")}
              >
                Ver todos <ArrowRight size={14} />
              </button>
            </div>
            {recent.length === 0 && (
              <p className="empty">As edições processadas aparecerão aqui.</p>
            )}
            {recent.slice(0, 5).map((r) => (
              <button
                className="activity-line"
                key={r.id}
                onClick={() => watch(r)}
              >
                <span className="tile-icon">
                  <Clock3 size={18} />
                </span>
                <span>
                  <b>
                    {journals.find((j) => j.id === r.journal)?.name ??
                      r.journal}
                  </b>
                  <small>
                    Edição de {r.edition.split("-").reverse().join("/")}
                    {r.created &&
                      " · " +
                        new Date(r.created).toLocaleString("pt-BR", {
                          day: "2-digit",
                          month: "2-digit",
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                  </small>
                </span>
                <span className="tag">
                  {statuses[r.status] ??
                    r.status.toLowerCase().replaceAll("_", " ")}
                </span>
              </button>
            ))}
          </section>
        )}
        <section>
          <div className="section-head">
            <h2>Automações por diário</h2>
            <CalendarClock size={19} />
          </div>
          {journals.length === 0 && (
            <p className="empty">Sua conta ainda não tem diários atribuídos.</p>
          )}
          {journals.map((j) => (
            <div className="journal-line" key={j.id}>
              {can("policies.write") ? (
                <button className="text-action" onClick={() => configure(j.id)}>
                  {j.name}
                </button>
              ) : (
                <span>{j.name}</span>
              )}
              <span className={"indicator " + (j.scheduled ? "on" : "")}>
                {j.scheduled ? "Ativa" : "Pausada"}
              </span>
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}
