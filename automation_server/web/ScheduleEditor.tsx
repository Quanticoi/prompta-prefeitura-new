import React, { useEffect, useState } from "react";
import { CalendarDays, Clock3, Plus, RefreshCw, X } from "lucide-react";
import { blankGroup, Group, readGroups, week, writeGroups } from "./schedule";

type Call = <T>(
  path: string,
  method?: string,
  body?: unknown,
  headers?: Record<string, string>,
) => Promise<T>;
type Schedule = {
  cron: string[];
  enabled: boolean;
  timezone: string;
  revision?: number;
  applied_revision?: number;
  applied_at?: string;
};
const zones = [
  "America/Sao_Paulo",
  "America/Manaus",
  "America/Rio_Branco",
  "America/Noronha",
  "UTC",
];

export function ScheduleEditor({
  journal,
  api,
  onSaved,
}: {
  journal: string;
  api: Call;
  onSaved: (enabled: boolean) => void;
}) {
  const base = "/journals/" + journal + "/schedules";
  const [stored, setStored] = useState<Schedule | null>(null);
  const [groups, setGroups] = useState<Group[]>([]),
    [advanced, setAdvanced] = useState<string | null>(null);
  const [zone, setZone] = useState("America/Sao_Paulo"),
    [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(true),
    [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState(""),
    [error, setError] = useState(""),
    [reload, setReload] = useState(0);
  function loadTimes(cron: string[]) {
    const parsed = readGroups(cron);
    setGroups(parsed ?? []);
    setAdvanced(parsed ? null : cron.join("\n"));
  }
  useEffect(() => {
    let current = true;
    setBusy(true);
    api<Schedule>(base)
      .then((s) => {
        if (!current) return;
        setStored(s);
        loadTimes(s.cron);
        setZone(
          !s.cron.length && !s.revision ? "America/Sao_Paulo" : s.timezone,
        );
        setEnabled(s.enabled);
        setDirty(false);
        setError("");
        setMessage("");
      })
      .catch((e) => {
        if (current) setError(e.message);
      })
      .finally(() => {
        if (current) setBusy(false);
      });
    return () => {
      current = false;
    };
  }, [base, reload, api]);
  useEffect(() => {
    if (!stored?.revision || stored.revision === stored.applied_revision)
      return;
    let current = true;
    const timer = window.setInterval(async () => {
      try {
        const s = await api<Schedule>(base);
        if (!current) return;
        if (s.revision !== stored.revision) {
          setError(
            "A agenda mudou em outra sessão. Recarregue a versão atual antes de continuar.",
          );
          window.clearInterval(timer);
        } else if (s.applied_revision === s.revision) setStored(s);
      } catch {
        /* A subsequent poll can still confirm the saved revision. */
      }
    }, 4000);
    return () => {
      current = false;
      window.clearInterval(timer);
    };
  }, [base, stored, api]);
  function change() {
    setDirty(true);
    setError("");
    setMessage("");
  }
  function edit(i: number, value: Group) {
    change();
    setGroups(groups.map((g, n) => (n === i ? value : g)));
  }
  async function save() {
    if (!stored) return;
    setBusy(true);
    setError("");
    try {
      const empty =
        !enabled && groups.length === 1 && groups[0].times.every((t) => !t);
      const cron =
        advanced !== null
          ? advanced
              .split("\n")
              .map((s) => s.trim())
              .filter(Boolean)
          : empty
            ? []
            : writeGroups(groups);
      if (enabled && !cron.length)
        throw Error("Informe um horário para ligar a automação.");
      if (cron.length > 12)
        throw Error("A agenda aceita até 12 expressões de horário.");
      const updated = await api<Schedule>(
        base,
        "PUT",
        { cron, timezone: zone, enabled },
        { "If-Match": String(stored.revision ?? 0) },
      );
      setStored(updated);
      setDirty(false);
      setMessage("");
      onSaved(updated.enabled);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function importTimes() {
    setBusy(true);
    try {
      const s = await api<Schedule>(base + "/workflow");
      change();
      loadTimes(s.cron);
      setZone(s.timezone);
      setMessage(
        "Horários importados. Confira a faixa e o fuso antes de salvar.",
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="schedule-card">
      <div className="section-head">
        <h2>Agendamento</h2>
        {stored && (
          <span className={"tag " + (stored.enabled ? "green" : "")}>
            {stored.enabled ? "Ativo" : "Pausado"}
          </span>
        )}
      </div>
      {error && (
        <p role="alert" className="error">
          {error}{" "}
          <button
            className="text-action"
            onClick={() => setReload((n) => n + 1)}
          >
            Recarregar agenda
          </button>
        </p>
      )}
      {!stored ? (
        <p role="status">
          {busy ? "Carregando agenda…" : "Agenda indisponível."}
        </p>
      ) : (
        <fieldset className="schedule-fields" disabled={busy}>
          <div className="toggle-row">
            <div>
              <strong>Automação deste diário</strong>
              <small>Executar a coleta nos dias e horários escolhidos.</small>
            </div>
            <button
              type="button"
              className="switch"
              role="switch"
              aria-label="Automação deste diário"
              aria-checked={enabled}
              onClick={() => {
                change();
                setEnabled(!enabled);
              }}
            >
              <span />
            </button>
          </div>
          <label>
            Fuso horário
            <select
              value={zone}
              onChange={(e) => {
                change();
                setZone(e.target.value);
              }}
            >
              {[...new Set([...zones, zone])].map((z) => (
                <option key={z} value={z}>
                  {z === "America/Sao_Paulo"
                    ? "Brasília · America/Sao_Paulo"
                    : z}
                </option>
              ))}
            </select>
          </label>
          {advanced !== null ? (
            <label>
              Expressões da agenda avançada
              <textarea
                value={advanced}
                rows={4}
                onChange={(e) => {
                  change();
                  setAdvanced(e.target.value);
                }}
              />
            </label>
          ) : (
            groups.map((g, i) => (
              <div className="time-group" key={i}>
                <div className="section-head">
                  <strong>
                    <CalendarDays size={16} /> Dias da semana
                  </strong>
                  {groups.length > 1 && (
                    <button
                      className="text-action"
                      onClick={() => {
                        change();
                        setGroups(groups.filter((_, n) => n !== i));
                      }}
                    >
                      Remover faixa {i + 1}
                    </button>
                  )}
                </div>
                <div
                  className="week"
                  role="group"
                  aria-label={"Dias da faixa " + (i + 1)}
                >
                  {week.map(([day, short, name]) => (
                    <button
                      type="button"
                      key={day}
                      aria-label={name}
                      aria-pressed={g.days.includes(day)}
                      onClick={() =>
                        edit(i, {
                          ...g,
                          days: g.days.includes(day)
                            ? g.days.filter((d) => d !== day)
                            : [...g.days, day],
                        })
                      }
                    >
                      {short}
                    </button>
                  ))}
                </div>
                <strong>
                  <Clock3 size={16} /> Horários
                </strong>
                <div className="times">
                  {g.times.map((t, k) => (
                    <div key={k}>
                      <input
                        type="time"
                        aria-label={`Horário ${k + 1} da faixa ${i + 1}`}
                        value={t}
                        onChange={(e) =>
                          edit(i, {
                            ...g,
                            times: g.times.map((v, n) =>
                              n === k ? e.target.value : v,
                            ),
                          })
                        }
                      />
                      {g.times.length > 1 && (
                        <button
                          className="icon-btn"
                          aria-label={"Remover horário " + (k + 1)}
                          onClick={() =>
                            edit(i, {
                              ...g,
                              times: g.times.filter((_, n) => n !== k),
                            })
                          }
                        >
                          <X size={15} />
                        </button>
                      )}
                    </div>
                  ))}
                  <button
                    className="text-action"
                    onClick={() => edit(i, { ...g, times: [...g.times, ""] })}
                  >
                    <Plus size={15} /> Adicionar horário
                  </button>
                </div>
              </div>
            ))
          )}
          {advanced === null && (
            <button
              className="text-action"
              onClick={() => {
                change();
                setGroups([...groups, blankGroup()]);
              }}
            >
              <Plus size={15} /> Adicionar faixa de dias
            </button>
          )}
          {advanced !== null && (
            <button
              className="text-action"
              onClick={() => {
                change();
                loadTimes([]);
              }}
            >
              Montar uma nova faixa de dias e horários
            </button>
          )}
          <div className="sync-actions">
            <button onClick={save}>
              <RefreshCw size={16} /> Salvar e sincronizar
            </button>
            <button className="secondary" onClick={importTimes}>
              Importar horários do workflow
            </button>
          </div>
          <p className="sync-note" role="status">
            {message ||
              (dirty
                ? "Alterações por salvar."
                : !stored.revision
                  ? "Agenda inicial do diário."
                  : stored.applied_revision === stored.revision
                    ? "Sincronizada com o agendador" +
                      (stored.applied_at
                        ? " em " +
                          new Date(stored.applied_at).toLocaleString("pt-BR")
                        : "") +
                      "."
                    : "Agenda salva. Aguardando confirmação do agendador.")}
          </p>
        </fieldset>
      )}
    </section>
  );
}
