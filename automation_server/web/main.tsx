import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import { Access } from "./Access";
import { KeywordEditor } from "./KeywordEditor";
import { Administration } from "./Administration";
import { Recipients } from "./JournalSettings";
import { ScheduleEditor } from "./ScheduleEditor";
import { Dashboard } from "./Dashboard";
import { Sidebar, groups } from "./WorkspaceNav";
import { ChevronRight, Layers3, Menu, Plus } from "lucide-react";
import { Topics } from "./Topics";
import { RunMonitor } from "./AgentTrail";

type User = {
  name: string;
  role: string;
  permissions: string[];
  csrf: string;
  run_mode: "homologacao" | "producao";
};
type Journal = {
  id: string;
  name: string;
  source: string;
  version: number;
  recipients?: string[];
  scheduled?: boolean;
};
type Run = {
  id: string;
  journal: string;
  edition: string;
  status: string;
  version: number;
  hash?: string;
};
type Envelope = {
  to: string[];
  subject: string;
  html: string;
  text: string;
  items: { title: string }[];
};
type Report = {
  hash: string;
  artifact: Envelope;
  findings: Row;
  manifest: { files: { url: string; section: string; sha256: string }[] };
};
type Row = Record<string, unknown>;
let csrf = "";
async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const response = await fetch("/api/v1" + path, {
    method,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf,
      ...headers,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json = await response.json();
  if (!response.ok)
    throw Error(
      typeof json.detail === "string"
        ? json.detail
        : "Confira os campos informados.",
    );
  return json;
}
const displayDate = (v: string) => v.split("-").reverse().join("/");
const pageHash = (p: string) =>
  "#/" +
  p
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replaceAll(" ", "-");
const statusName = (s: string) => s.toLowerCase().replaceAll("_", " ");
function Table({ rows, primary }: { rows: Row[]; primary?: string[] }) {
  if (!rows.length) return <p>Nenhum registro encontrado.</p>;
  const cols = primary ?? Object.keys(rows[0]);
  const titles: Record<string, string> = {
    at: "Data e hora",
    action: "Evento",
    journal: "Diário",
    agent: "Agente",
    model: "Modelo",
    started: "Início",
    result: "Resultado",
    input_tokens: "Tokens de entrada",
    output_tokens: "Tokens de saída",
  };
  function cell(k: string, v: unknown) {
    if (v == null) return "—";
    if ((k === "started" || k === "at") && typeof v === "string")
      return new Date(v).toLocaleString("pt-BR");
    return typeof v === "object" ? JSON.stringify(v) : String(v);
  }
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {cols.map((k) => (
              <th key={k}>{titles[k] ?? k}</th>
            ))}
            {primary && <th>Detalhes</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {cols.map((k) => (
                <td key={k}>{cell(k, r[k])}</td>
              ))}
              {primary && (
                <td>
                  <details>
                    <summary>Consultar</summary>
                    <pre>{JSON.stringify(r, null, 2)}</pre>
                  </details>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function App() {
  const [user, setUser] = useState<User | null>(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [notice, setNotice] = useState("");
  const [journals, setJournals] = useState<Journal[]>([]),
    [journal, setJournal] = useState(""),
    [page, setPage] = useState("Painel principal");
  const [mobileNav, setMobileNav] = useState(false);
  const [reviewCount, setReviewCount] = useState<number | null>(null);
  const [recent, setRecent] = useState<Run[]>([]);
  const [runs, setRuns] = useState<Run[]>([]),
    [reviews, setReviews] = useState<Run[]>([]),
    [selected, setSelected] = useState<Run | null>(null),
    [report, setReport] = useState<Report | null>(null);
  const [date, setDate] = useState("2026-11-27"),
    [dateFilter, setDateFilter] = useState(""),
    [ids, setIds] = useState<string[]>([]),
    [reason, setReason] = useState("");
  const [rows, setRows] = useState<Row[]>([]),
    [detail, setDetail] = useState<Row | null>(null),
    [query, setQuery] = useState("");
  const [rules, setRules] = useState("[]"),
    [policy, setPolicy] = useState({ version: 1, hash: "", published: true }),
    [sample, setSample] = useState("");
  const [policyControls, setPolicyControls] = useState("{}"),
    [versions, setVersions] = useState<
      { version: number; rules: Row[]; config: Row }[]
    >([]);
  const [guard, setGuard] = useState({
      max_model_chars: 45000,
      max_model_calls: 100,
      mask_email: true,
    }),
    [guardVersion, setGuardVersion] = useState(1);
  const [answer, setAnswer] = useState(""),
    [conversation, setConversation] = useState("");
  const [tab, setTab] = useState("Boletim");
  const [stateFilter, setStateFilter] = useState(""),
    [overview, setOverview] = useState<{
      states: { status: string; count: number }[];
      usage: { input: number | null; output: number | null; calls: number };
    } | null>(null);
  const [busy, setBusy] = useState(false);
  const [batchRuns, setBatchRuns] = useState<Pick<Run, "id" | "journal">[]>([]);
  const [watched, setWatched] = useState<Pick<Run, "id" | "journal"> | null>(
    null,
  );
  const [runMode, setRunMode] = useState<User["run_mode"]>("homologacao");
  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function session() {
    const current = await api<User>("/me");
    csrf = current.csrf;
    setUser(current);
    setRunMode(current.run_mode);
    if (current.run_mode === "producao")
      setDate(
        new Intl.DateTimeFormat("sv-SE", {
          timeZone: "America/Sao_Paulo",
        }).format(new Date()),
      );
    setPage("Painel principal");
    setOverview(null);
    setReviewCount(null);
    setRecent([]);
    const list = await api<Journal[]>("/journals");
    setJournals(list);
    setJournal(list[0]?.id ?? "");
    setIds(list.map((j) => j.id));
  }
  useEffect(() => {
    session()
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    if (!user) return;
    let live = true;
    setDetail(null);
    setRows([]);
    setSelected(null);
    setReport(null);
    async function load() {
      if (page === "Mesa de aprovação") {
        const data = await api<Run[]>("/reviews");
        if (live) setReviews(data);
      }
      if (page === "Painel principal") {
        const [stats, latest, queue, scoped] = await Promise.all([
          user!.permissions.includes("runs.read")
            ? api<NonNullable<typeof overview>>("/overview")
            : null,
          user!.permissions.includes("runs.read") ? api<Run[]>("/runs") : [],
          user!.permissions.includes("review.decide")
            ? api<Run[]>("/reviews")
            : null,
          api<Journal[]>("/journals"),
        ]);
        if (live) {
          setOverview(stats);
          setRecent(latest);
          setReviewCount(queue?.length ?? null);
          setJournals(scoped);
        }
      }
      if (page === "Processamentos" || page === "Consumo") {
        const stats = await api<NonNullable<typeof overview>>("/overview");
        if (live) setOverview(stats);
      }
      if (page === "Processamentos") {
        const params = new URLSearchParams();
        if (dateFilter) params.set("edition", dateFilter);
        if (stateFilter) params.set("status", stateFilter);
        const data = await api<Run[]>("/runs?" + params);
        if (live) setRuns(data);
      }
      if (page === "Políticas" && journal) {
        const data = await api<
          {
            version: number;
            hash: string;
            published: boolean;
            rules: Row[];
            config: Row;
          }[]
        >("/journals/" + journal + "/policies");
        if (live) {
          setPolicy(data[0]);
          setVersions(data);
          setPolicyControls(JSON.stringify(data[0].config, null, 2));
          setRules(JSON.stringify(data[0].rules, null, 2));
        }
      }
      if (page === "Guardrails") {
        const g = await api<{ version: number; controls: Row }>("/guardrails");
        if (live) {
          setGuardVersion(g.version);
          setGuard({
            max_model_chars: 45000,
            max_model_calls: 100,
            mask_email: true,
            ...g.controls,
          });
        }
      }
      const path: Record<string, string> = {
        Auditoria: "/audit/events",
        Consumo: "/usage",
        Usuários: "/users",
        Papéis: "/roles",
      };
      if (path[page]) {
        const result = await api<Row[]>(path[page]);
        if (live) setRows(result);
      }
    }
    const reload = () =>
      load().catch((e) => {
        if (live) setError(e.message);
      });
    reload();
    const timer = [
      "Painel principal",
      "Processamentos",
      "Mesa de aprovação",
    ].includes(page)
      ? window.setInterval(reload, 10000)
      : undefined;
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [page, journal, user, dateFilter, stateFilter]);
  function navigate(name: string) {
    if (name !== page) setRows([]);
    if (location.hash !== pageHash(name))
      history.pushState(null, "", pageHash(name));
    setMobileNav(false);
    setWatched(null);
    setBatchRuns([]);
    setPage(name);
    setError("");
    setNotice("");
  }
  function followBatch(batch: { runs: Pick<Run, "id" | "journal">[] }) {
    if (!user?.permissions.includes("runs.read")) {
      setNotice("Processamento solicitado.");
      return;
    }
    navigate("Processamentos");
    setDetail(null);
    setDateFilter("");
    setStateFilter("");
    setBatchRuns(batch.runs);
    setWatched(batch.runs[0] ?? null);
  }
  const journalName = (id: string) =>
    journals.find((j) => j.id === id)?.name ?? id;
  const links: Record<string, string> = {
    "Painel principal": "",
    "Mesa de aprovação": "review.decide",
    "Processar edição": "runs.create",
    Processamentos: "runs.read",
    Políticas: "policies.write",
    Agendamentos: "policies.write",
    Destinatários: "policies.write",
    "Restrições de pauta": user?.permissions.includes("topic.manage")
      ? "topic.manage"
      : "topic.propose",
    Guardrails: "roles.manage",
    Histórico: "history.read",
    Auditoria: "audit.read",
    Consumo: "runs.read",
    Usuários: "users.manage",
    Papéis: "roles.manage",
  };
  const allowed = (p: string) =>
    p === "Painel principal" || !!user?.permissions.includes(links[p]);
  const section = groups.find((g) => g.pages.includes(page));
  useEffect(() => {
    if (!mobileNav) return;
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setMobileNav(false);
        document.querySelector<HTMLButtonElement>(".mobile-menu")?.focus();
      }
    }
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [mobileNav]);
  useEffect(() => {
    if (!user) return;
    function restore() {
      setRows([]);
      setPage(
        Object.keys(links).find(
          (p) => pageHash(p) === location.hash && allowed(p),
        ) ?? "Painel principal",
      );
      setMobileNav(false);
      setWatched(null);
      setBatchRuns([]);
      setNotice("");
      setError("");
    }
    restore();
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, [user]);
  const button = (text: string, fn: () => Promise<void>) => (
    <button disabled={busy} onClick={() => act(fn)}>
      {text}
    </button>
  );
  if (loading) return <main aria-live="polite">Carregando sessão…</main>;
  if (!user) return <Access api={api} onAuthenticated={session} />;
  return (
    <div className="shell">
      {mobileNav && (
        <button
          className="menu-scrim"
          aria-label="Fechar navegação"
          onClick={() => setMobileNav(false)}
        />
      )}
      <aside
        className={mobileNav ? "sidebar open" : "sidebar"}
        aria-label="Menu da plataforma"
      >
        <div className="wordmark">
          <span className="logo-bars" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          Prompta<span className="logo-dot">.</span>
        </div>
        <Sidebar
          page={page}
          allowed={allowed}
          navigate={navigate}
          close={() => setMobileNav(false)}
        />
        <footer>
          <div className="person">
            <span className="avatar">
              {user.name.trim().slice(0, 1).toUpperCase()}
            </span>
            <div>
              <b>{user.name}</b>
              <small>
                {user.role === "root"
                  ? "Administrador global"
                  : user.role === "admin"
                    ? "Administrador de diário"
                    : user.role}
              </small>
            </div>
          </div>
          {button("Sair", async () => {
            await api("/session", "DELETE");
            csrf = "";
            history.replaceState(null, "", "/");
            setMobileNav(false);
            setUser(null);
            setRows([]);
            setAnswer("");
            setConversation("");
            setDetail(null);
            setReport(null);
            setRuns([]);
            setWatched(null);
            setBatchRuns([]);
            setReviews([]);
          })}
        </footer>
      </aside>
      <main className="workspace">
        <div className="workspace-bar">
          <button
            className="mobile-menu icon-btn"
            aria-label="Abrir menu"
            aria-expanded={mobileNav}
            onClick={() => setMobileNav(!mobileNav)}
          >
            <Menu />
          </button>
          <div className="crumb">
            <Layers3 size={16} /> Espaço editorial <ChevronRight size={13} />
            <b>{section?.name ?? page}</b>
          </div>
          <span className="environment">
            <i />
            {user.run_mode === "homologacao" ? "Homologação" : "Produção"}
          </span>
        </div>
        <div className="workspace-body">
          <header className="page-head">
            <div>
              {page === "Painel principal" && (
                <p className="date-line">
                  {new Intl.DateTimeFormat("pt-BR", {
                    weekday: "long",
                    day: "numeric",
                    month: "long",
                    timeZone: "America/Sao_Paulo",
                  }).format(new Date())}
                </p>
              )}
              <h1>{section?.name ?? page}</h1>
            </div>
            {page === "Painel principal" && allowed("Processar edição") && (
              <button onClick={() => navigate("Processar edição")}>
                <Plus size={17} /> Processar edição
              </button>
            )}
          </header>
          {section && (
            <nav className="hub-tabs" aria-label={"Seções de " + section.name}>
              {section.pages.filter(allowed).map((p) => (
                <button
                  key={p}
                  aria-current={page === p ? "page" : undefined}
                  onClick={() => navigate(p)}
                >
                  {p === "Guardrails" ? "Limites de uso" : p}
                </button>
              ))}
            </nav>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {notice && (
            <p role="status" className="notice">
              {notice}
            </p>
          )}
          {page === "Painel principal" && (
            <Dashboard
              journals={journals}
              recent={recent}
              states={overview?.states ?? null}
              permissions={user.permissions}
              reviewCount={reviewCount}
              open={navigate}
              watch={(r) => {
                navigate("Processamentos");
                setWatched(r);
              }}
              configure={(id) => {
                navigate("Agendamentos");
                setJournal(id);
              }}
            />
          )}
          {page === "Processar edição" && (
            <section>
              <h2>Nova execução</h2>
              <label>
                Data da edição
                <input
                  type="date"
                  value={date}
                  onChange={(e) => setDate(e.target.value)}
                />
              </label>
              <div className="actions">
                {["Hoje", "Ontem", "Última sexta"].map((n, i) => (
                  <button
                    key={n}
                    onClick={() => {
                      const local = new Date().toLocaleDateString("sv-SE", {
                        timeZone: "America/Sao_Paulo",
                      });
                      const d = new Date(local + "T12:00:00Z");
                      d.setUTCDate(
                        d.getUTCDate() -
                          (i === 0
                            ? 0
                            : i === 1
                              ? 1
                              : (d.getUTCDay() + 2) % 7 || 7),
                      );
                      setDate(d.toISOString().slice(0, 10));
                    }}
                  >
                    {n}
                  </button>
                ))}
              </div>
              <fieldset>
                <legend>Diários</legend>
                {journals.map((j) => (
                  <label key={j.id}>
                    <input
                      type="checkbox"
                      checked={ids.includes(j.id)}
                      onChange={() =>
                        setIds(
                          ids.includes(j.id)
                            ? ids.filter((i) => i !== j.id)
                            : [...ids, j.id],
                        )
                      }
                    />
                    {j.name}
                  </label>
                ))}
              </fieldset>
              <label>
                Modalidade · America/Sao_Paulo
                <select
                  value={runMode}
                  onChange={(e) =>
                    setRunMode(e.target.value as User["run_mode"])
                  }
                >
                  <option value="homologacao">Homologação</option>
                  {user.run_mode === "producao" && (
                    <option value="producao">Produção</option>
                  )}
                </select>
              </label>
              <p>
                Destino após aprovação individual{" "}
                <strong>
                  {runMode === "homologacao"
                    ? "rui.lima@fsbholding.com.br"
                    : "Usuários ativos com acesso de leitura ao diário"}
                </strong>
              </p>
              {runMode === "producao" &&
                journals
                  .filter((j) => ids.includes(j.id))
                  .map((j) => (
                    <p key={j.id}>
                      {j.name} ·{" "}
                      {j.recipients?.join(", ") || "Sem destinatários"}
                    </p>
                  ))}
              {button("Solicitar processamento", async () => {
                const b = await api<{ runs: Pick<Run, "id" | "journal">[] }>(
                  "/run-batches",
                  "POST",
                  { journal_ids: ids, edition_date: date, mode: runMode },
                  { "Idempotency-Key": crypto.randomUUID() },
                );
                followBatch(b);
              })}
            </section>
          )}
          {page === "Processamentos" && (
            <section>
              {batchRuns.length > 1 && (
                <label>
                  Acompanhar diário do lote
                  <select
                    value={watched?.id}
                    onChange={(e) => {
                      setWatched(
                        batchRuns.find((r) => r.id === e.target.value) ?? null,
                      );
                      setDetail(null);
                    }}
                  >
                    {batchRuns.map((r) => (
                      <option key={r.id} value={r.id}>
                        {journalName(r.journal)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {watched && (
                <RunMonitor
                  key={watched.id}
                  id={watched.id}
                  name={journalName(watched.journal)}
                  api={api}
                />
              )}
              <label>
                Filtrar por situação
                <select
                  value={stateFilter}
                  onChange={(e) => setStateFilter(e.target.value)}
                >
                  <option value="">Todas as situações</option>
                  {overview?.states.map((s) => (
                    <option key={s.status} value={s.status}>
                      {statusName(s.status)} · {s.count}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Filtrar por edição
                <input
                  type="date"
                  value={dateFilter}
                  onChange={(e) => setDateFilter(e.target.value)}
                />
              </label>
              {!runs.length && <p>Nenhuma execução para o período.</p>}
              {runs.map((r) => (
                <button
                  className="line"
                  key={r.id}
                  onClick={() =>
                    act(async () => {
                      setWatched(r);
                      setBatchRuns([]);
                      setDetail(await api<Row>("/runs/" + r.id));
                    })
                  }
                >
                  <b>{journalName(r.journal)}</b> {displayDate(r.edition)} ·{" "}
                  {statusName(r.status)}
                </button>
              ))}
              {detail && (
                <>
                  <h2>Detalhes da execução</h2>
                  {user.permissions.includes("history.read") &&
                    button("Perguntar sobre a execução", async () => {
                      const conversation = await api<{ id: string }>(
                        "/conversations?source_run=" + detail.id,
                        "POST",
                      );
                      setConversation(conversation.id);
                      setQuery("");
                      setAnswer("");
                      navigate("Histórico");
                    })}
                  {detail.status === "REJEITADO" &&
                    user.permissions.includes("runs.create") &&
                    button("Corrigir versão rejeitada", async () => {
                      await api(
                        "/reports/" +
                          detail.id +
                          "/versions/" +
                          detail.report_version +
                          "/revise",
                        "POST",
                      );
                      setNotice("Nova versão solicitada para revisão.");
                    })}
                  <details>
                    <summary>Dados da execução</summary>
                    <pre>{JSON.stringify(detail, null, 2)}</pre>
                  </details>
                  {user.permissions.includes("runs.create") &&
                    button("Reprocessar edição", async () => {
                      const batch = await api<{
                        runs: Pick<Run, "id" | "journal">[];
                      }>(
                        "/runs/" + detail.id + "/reprocess",
                        "POST",
                        undefined,
                        {
                          "Idempotency-Key": crypto.randomUUID(),
                        },
                      );
                      followBatch(batch);
                    })}
                </>
              )}
            </section>
          )}
          {page === "Mesa de aprovação" && (
            <div className="desk">
              <section>
                <h2>Fila de revisão</h2>
                {!reviews.length && <p>Nenhum boletim aguarda decisão.</p>}
                {reviews.map((r) => (
                  <button
                    key={r.id}
                    className="line"
                    disabled={busy}
                    onClick={() =>
                      act(async () => {
                        const v = await api<Report>(
                          "/reports/" +
                            r.id +
                            "/versions/" +
                            r.version +
                            "/preview",
                        );
                        setSelected(r);
                        setReport(v);
                        setTab("Boletim");
                        setReason("");
                      })
                    }
                  >
                    <b>{journalName(r.journal)}</b>
                    <small>
                      {displayDate(r.edition)} · versão {r.version}
                    </small>
                  </button>
                ))}
              </section>
              {selected && report && (
                <section>
                  <h2>{report.artifact.subject}</h2>
                  <p>Para {report.artifact.to.join(", ")}</p>
                  <div className="actions">
                    {[
                      "Boletim",
                      "Texto",
                      "Fontes",
                      "Qualidade",
                      ...(user.permissions.includes("topic.propose")
                        ? ["Reportar tema"]
                        : []),
                    ].map((t) => (
                      <button
                        aria-pressed={tab === t}
                        key={t}
                        onClick={() => setTab(t)}
                      >
                        {t}
                      </button>
                    ))}
                  </div>
                  {tab === "Boletim" && (
                    <iframe
                      title="Prévia do boletim"
                      sandbox=""
                      srcDoc={report.artifact.html}
                    />
                  )}{" "}
                  {tab === "Texto" && <pre>{report.artifact.text}</pre>}
                  {tab === "Reportar tema" && (
                    <Topics
                      key={selected.id}
                      journal={selected.journal}
                      api={api}
                      act={act}
                      propose
                      manage={false}
                      origin={{
                        run: selected.id,
                        version: selected.version,
                        titles: report.artifact.items.map((i) => i.title),
                      }}
                    />
                  )}
                  {tab === "Fontes" && (
                    <ul>
                      {report.manifest.files.map((f) => (
                        <li key={f.sha256}>
                          <a href={f.url} target="_blank" rel="noreferrer">
                            {f.section}
                          </a>
                        </li>
                      ))}
                    </ul>
                  )}
                  {tab === "Qualidade" && (
                    <p>
                      {report.findings.passed
                        ? "Qualidade aprovada"
                        : "Qualidade bloqueada"}{" "}
                      · {String(report.findings.sources)} fonte(s) ·{" "}
                      {String(report.findings.items)} pauta(s)
                    </p>
                  )}
                  <label>
                    Motivo da rejeição
                    <textarea
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </label>
                  <div className="actions">
                    {(["aprovar", "rejeitar"] as const).map((d) => (
                      <button
                        key={d}
                        disabled={busy || (d === "rejeitar" && !reason.trim())}
                        onClick={() =>
                          act(async () => {
                            await api(
                              "/reports/" +
                                selected.id +
                                "/versions/" +
                                selected.version +
                                "/decisions",
                              "POST",
                              {
                                decision: d,
                                expected_hash: report.hash,
                                reason,
                              },
                            );
                            setReport(null);
                            setSelected(null);
                            setReviews(await api<Run[]>("/reviews"));
                            setNotice("Decisão registrada.");
                          })
                        }
                      >
                        {d === "aprovar" ? "Aprovar versão" : "Rejeitar versão"}
                      </button>
                    ))}
                  </div>
                </section>
              )}
            </div>
          )}
          {page === "Políticas" && (
            <section>
              <label>
                Diário
                <select
                  value={journal}
                  onChange={(e) => setJournal(e.target.value)}
                >
                  {journals.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.name}
                    </option>
                  ))}
                </select>
              </label>
              <h2>Palavras e pesos · v{policy.version}</h2>
              <label>
                Carregar regras de uma versão
                <select
                  defaultValue=""
                  onChange={(e) => {
                    const v = versions.find(
                      (v) => v.version === Number(e.target.value),
                    );
                    if (v) {
                      setRules(JSON.stringify(v.rules, null, 2));
                      setPolicyControls(JSON.stringify(v.config, null, 2));
                    }
                  }}
                >
                  <option value="">Selecionar versão</option>
                  {versions.map((v) => (
                    <option key={v.version} value={v.version}>
                      {v.version}
                    </option>
                  ))}
                </select>
              </label>
              <details className="advanced">
                <summary>Regras avançadas de negócio e qualidade</summary>
                <label>
                  Configuração da política
                  <textarea
                    rows={5}
                    value={policyControls}
                    onChange={(e) => setPolicyControls(e.target.value)}
                  />
                </label>
              </details>
              <KeywordEditor value={rules} onChange={setRules} />
              <label>
                Texto para simulação
                <textarea
                  value={sample}
                  onChange={(e) => setSample(e.target.value)}
                />
              </label>
              <div className="actions">
                {button("Simular", async () =>
                  setDetail(
                    await api<Row>(
                      "/journals/" + journal + "/policies/simulate",
                      "POST",
                      {
                        rules: JSON.parse(rules),
                        config: JSON.parse(policyControls),
                        text: sample,
                      },
                    ),
                  ),
                )}
                {button("Salvar rascunho", async () => {
                  const r = await api<{ version: number; hash: string }>(
                    "/journals/" + journal + "/policies",
                    "POST",
                    {
                      rules: JSON.parse(rules),
                      config: JSON.parse(policyControls),
                    },
                    { "If-Match": String(policy.version) },
                  );
                  setPolicy({ ...r, published: false });
                })}
                {!policy.published &&
                  button("Publicar versão salva", async () => {
                    await api(
                      "/journals/" +
                        journal +
                        "/policies/" +
                        policy.version +
                        "/publish",
                      "POST",
                      undefined,
                      { "If-Match": policy.hash },
                    );
                    setPolicy({ ...policy, published: true });
                    setNotice("Política publicada.");
                  })}
              </div>
              {detail && <pre>{JSON.stringify(detail, null, 2)}</pre>}
            </section>
          )}
          {page === "Histórico" && (
            <section>
              <label>
                Buscar nos boletins aprovados de{" "}
                {user.run_mode === "homologacao" ? "homologação" : "produção"}
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </label>
              {button("Pesquisar", async () =>
                setRows(
                  await api<Row[]>(
                    "/history/search?mode=" +
                      user.run_mode +
                      "&q=" +
                      encodeURIComponent(query),
                  ),
                ),
              )}
              {button("Consultar evidências", async () => {
                const id =
                  conversation ||
                  (await api<{ id: string }>("/conversations", "POST")).id;
                setConversation(id);
                const a = await api<{ answer: string; citations: Row[] }>(
                  "/conversations/" + id + "/messages",
                  "POST",
                  {
                    question: query,
                    include_homologacao: user.run_mode === "homologacao",
                  },
                );
                setAnswer(a.answer);
                setRows(a.citations);
              })}
              {answer && <p>{answer}</p>}
              <Table rows={rows} />
            </section>
          )}
          {(page === "Agendamentos" ||
            page === "Destinatários" ||
            page === "Restrições de pauta") && (
            <>
              <label>
                Diário
                <select
                  value={journal}
                  onChange={(e) => setJournal(e.target.value)}
                >
                  {journals.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.name}
                    </option>
                  ))}
                </select>
              </label>
              {page === "Restrições de pauta" ? (
                <Topics
                  key={journal}
                  journal={journal}
                  api={api}
                  act={act}
                  propose={user.permissions.includes("topic.propose")}
                  manage={user.permissions.includes("topic.manage")}
                />
              ) : !journal ? (
                <p>Nenhum diário disponível para sua conta.</p>
              ) : page === "Agendamentos" ? (
                <ScheduleEditor
                  key={journal}
                  journal={journal}
                  api={api}
                  onSaved={(enabled) =>
                    setJournals((list) =>
                      list.map((j) =>
                        j.id === journal ? { ...j, scheduled: enabled } : j,
                      ),
                    )
                  }
                />
              ) : (
                <Recipients
                  key={journal}
                  journal={journal}
                  api={api}
                  run={act}
                />
              )}
            </>
          )}
          {page === "Guardrails" && (
            <section>
              <h2>Política global · v{guardVersion}</h2>
              <label>
                Caracteres por chamada de modelo
                <input
                  type="number"
                  min="1000"
                  max="500000"
                  value={guard.max_model_chars}
                  onChange={(e) =>
                    setGuard({
                      ...guard,
                      max_model_chars: Number(e.target.value),
                    })
                  }
                />
              </label>
              <label>
                Chamadas de modelo por execução
                <input
                  type="number"
                  min="1"
                  max="2000"
                  value={guard.max_model_calls}
                  onChange={(e) =>
                    setGuard({
                      ...guard,
                      max_model_calls: Number(e.target.value),
                    })
                  }
                />
              </label>
              <label>
                <span>
                  <input
                    type="checkbox"
                    checked={guard.mask_email}
                    onChange={(e) =>
                      setGuard({ ...guard, mask_email: e.target.checked })
                    }
                  />{" "}
                  Mascarar endereços de e-mail
                </span>
              </label>
              {button("Publicar limites", async () => {
                const g = await api<{ version: number }>(
                  "/guardrails",
                  "PUT",
                  guard,
                  { "If-Match": String(guardVersion) },
                );
                setGuardVersion(g.version);
                setNotice("Limites publicados.");
              })}
            </section>
          )}
          {["Usuários", "Papéis"].includes(page) && (
            <Administration
              key={page}
              page={page}
              rows={
                rows as unknown as React.ComponentProps<
                  typeof Administration
                >["rows"]
              }
              journals={journals}
              api={api}
              permissions={user.permissions}
              run={act}
              refresh={async () =>
                setRows(
                  await api<Row[]>(page === "Papéis" ? "/roles" : "/users"),
                )
              }
            />
          )}
          {["Auditoria", "Consumo"].includes(page) && (
            <section>
              <h2>
                {page === "Auditoria"
                  ? "Eventos de auditoria"
                  : "Chamadas de modelo"}
              </h2>
              {page === "Consumo" && overview && (
                <p>
                  {overview.usage.calls} chamadas ·{" "}
                  {overview.usage.input ?? "—"} tokens de entrada ·{" "}
                  {overview.usage.output ?? "—"} de saída
                </p>
              )}
              <Table
                rows={rows}
                primary={
                  page === "Auditoria"
                    ? ["at", "action", "journal"]
                    : ["started", "journal", "agent", "model", "result"]
                }
              />
            </section>
          )}
        </div>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
