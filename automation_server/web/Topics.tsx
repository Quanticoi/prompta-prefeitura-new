import React, { useEffect, useState } from "react";
type Call = <T>(
  path: string,
  method?: string,
  body?: unknown,
  headers?: Record<string, string>,
) => Promise<T>;
type Rule = {
  name: string;
  aliases: string[];
  context: string[];
  exceptions: string[];
  category: string;
};
type Topic = {
  id: string;
  revision: number;
  state: string;
  requested: string;
  config: Rule;
  starts: string;
  ends: string | null;
  reason: string;
};
type Props = {
  journal: string;
  api: Call;
  act: (fn: () => Promise<void>) => Promise<void>;
  manage: boolean;
  propose: boolean;
  origin?: { run: string; version: number; titles: string[] };
};
const empty: Rule = {
  name: "",
  aliases: [],
  context: [],
  exceptions: [],
  category: "todas",
};
function localDate(value: string) {
  const d = new Date(value);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
export function Topics({ journal, api, act, manage, propose, origin }: Props) {
  const [list, setList] = useState<Topic[]>([]),
    [editing, edit] = useState<Topic | null>(null),
    [rule, setRule] = useState<Rule>(empty);
  const [instruction, setInstruction] = useState(""),
    [reason, setReason] = useState(""),
    [starts, setStarts] = useState(localDate(new Date().toISOString())),
    [ends, setEnds] = useState("");
  const [item, setItem] = useState(""),
    [notice, setNotice] = useState(""),
    [versions, setVersions] = useState<
      {
        revision: number;
        state: string;
        reason: string;
        actor: string;
        changed: string;
        actor_name: string;
        affected_runs: string[];
      }[]
    >([]);
  const base = "/journals/" + journal + "/topics";
  async function refresh() {
    setList(await api<Topic[]>(base));
  }
  useEffect(() => {
    let mounted = true;
    act(async () => {
      const data = await api<Topic[]>(base);
      if (mounted) setList(data);
    });
    return () => {
      mounted = false;
    };
  }, [journal]);
  function select(t: Topic | null) {
    edit(t);
    setRule(t?.config ?? empty);
    setReason("");
    setInstruction(t?.requested ?? "");
    setVersions([]);
    setStarts(localDate(t?.starts ?? new Date().toISOString()));
    setEnds(t?.ends ? localDate(t.ends) : "");
  }
  async function change(state: string) {
    if (!editing) return;
    const result = await api<{ affected: number }>(
      base + "/" + editing.id + "/revisions",
      "POST",
      {
        state,
        rule: {
          ...rule,
          aliases: rule.aliases.filter(Boolean),
          context: rule.context.filter(Boolean),
          exceptions: rule.exceptions.filter(Boolean),
        },
        reason,
        starts: new Date(starts).toISOString(),
        ends: ends ? new Date(ends).toISOString() : null,
      },
      { "If-Match": String(editing.revision) },
    );
    select(null);
    await refresh();
    setNotice("Decisão registrada. Boletins bloqueados: " + result.affected);
  }
  return (
    <section>
      <h2>{origin ? "Reportar tema" : "Restrições de pauta"}</h2>
      {!origin && (
        <ul>
          {list.map((t) => (
            <li key={t.id}>
              <button onClick={() => select(t)}>
                {t.config.name} · {t.state.toLowerCase()} · v{t.revision}
              </button>
            </li>
          ))}
        </ul>
      )}
      {editing && (
        <button onClick={() => select(null)}>Voltar às propostas</button>
      )}
      {(editing || propose) && (
        <fieldset key={journal}>
          <legend>{editing ? "Orientação registrada" : "Nova proposta"}</legend>
          {origin && (
            <label>
              Pauta de origem
              <select
                value={item}
                onChange={(e) => {
                  setItem(e.target.value);
                  setRule({
                    ...empty,
                    name: origin.titles[Number(e.target.value)] ?? "",
                  });
                }}
              >
                <option value="">Selecione a pauta</option>
                {origin.titles.map((t, i) => (
                  <option key={i} value={i}>
                    {t}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            Orientação editorial
            <textarea
              disabled={!!editing}
              value={instruction}
              onChange={(e) => setInstruction(e.target.value)}
            />
          </label>
          {!editing && propose && (
            <button
              disabled={!instruction.trim()}
              onClick={() =>
                act(async () => {
                  setRule(
                    await api<Rule>(base + "/suggest", "POST", {
                      instruction,
                      selected_title:
                        origin && item !== ""
                          ? origin.titles[Number(item)]
                          : "",
                    }),
                  );
                  setNotice(
                    "Confira o tema, as expressões e a abrangência antes de registrar.",
                  );
                })
              }
            >
              Sugerir tema
            </button>
          )}
          <label>
            Tema identificado
            <input
              value={rule.name}
              onChange={(e) => setRule({ ...rule, name: e.target.value })}
            />
          </label>
          {(["aliases", "context", "exceptions"] as const).map((k, i) => (
            <label key={k}>
              {
                [
                  "Expressões equivalentes",
                  "Contextos que confirmam o tema",
                  "Expressões de exceção",
                ][i]
              }{" "}
              (uma por linha)
              <textarea
                value={rule[k].join("\n")}
                onChange={(e) =>
                  setRule({ ...rule, [k]: e.target.value.split("\n") })
                }
              />
            </label>
          ))}
          <label>
            Abrangência
            <select
              value={rule.category}
              onChange={(e) => setRule({ ...rule, category: e.target.value })}
            >
              <option value="todas">Todas as categorias</option>
              <option value="propositiva">Somente propositivas</option>
            </select>
          </label>
          {!editing && propose && (
            <button
              disabled={
                !rule.name.trim() ||
                !instruction.trim() ||
                (!!origin && item === "")
              }
              onClick={() =>
                act(async () => {
                  const clean = {
                    ...rule,
                    aliases: rule.aliases.filter(Boolean),
                    context: rule.context.filter(Boolean),
                    exceptions: rule.exceptions.filter(Boolean),
                  };
                  await api(base, "POST", {
                    instruction,
                    rule: clean,
                    ...(origin
                      ? {
                          source_run: origin.run,
                          source_version: origin.version,
                          source_item: Number(item),
                        }
                      : {}),
                  });
                  select(null);
                  setItem("");
                  await refresh();
                  setNotice("Proposta registrada para confirmação.");
                })
              }
            >
              Registrar proposta
            </button>
          )}
          {editing && manage && (
            <>
              <label>
                Motivo da decisão
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>
              <label>
                Início (hora local)
                <input
                  type="datetime-local"
                  value={starts}
                  onChange={(e) => setStarts(e.target.value)}
                />
              </label>
              <label>
                Término opcional
                <input
                  type="datetime-local"
                  value={ends}
                  onChange={(e) => setEnds(e.target.value)}
                />
              </label>
              {["ATIVO", "PROPOSTO"].includes(editing.state) && (
                <div className="actions">
                  <button
                    disabled={!reason.trim() || !starts}
                    onClick={() => act(() => change("ATIVO"))}
                  >
                    {editing.state === "ATIVO"
                      ? "Salvar nova revisão"
                      : "Confirmar suspensão"}
                  </button>
                  <button
                    disabled={!reason.trim()}
                    onClick={() =>
                      act(() =>
                        change(
                          editing.state === "ATIVO" ? "LIBERADO" : "RECUSADO",
                        ),
                      )
                    }
                  >
                    {editing.state === "ATIVO"
                      ? "Liberar tema"
                      : "Recusar proposta"}
                  </button>
                </div>
              )}
              <button
                onClick={() =>
                  act(async () =>
                    setVersions(
                      await api(base + "/" + editing.id + "/revisions"),
                    ),
                  )
                }
              >
                Histórico de alterações
              </button>
              {versions.map((v) => (
                <p key={v.revision}>
                  v{v.revision} · {v.state} ·{" "}
                  {new Date(v.changed).toLocaleString("pt-BR")} · {v.actor} ·{" "}
                  {v.reason} · {v.actor_name} · Execuções afetadas:{" "}
                  {v.affected_runs.join(", ") || "nenhuma"}
                </p>
              ))}
            </>
          )}
        </fieldset>
      )}
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
