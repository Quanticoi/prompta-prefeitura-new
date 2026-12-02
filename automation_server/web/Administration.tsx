import React, { useEffect, useState } from "react";
import { AuthenticatorSetup } from "./AuthenticatorSetup";
type Row = {
  id: string;
  name: string;
  email: string;
  scopes: string[];
  permissions: string[];
  role: string;
  active: boolean;
  revision: number;
};
type Journal = { id: string; name: string };
type Props = {
  page: string;
  rows: Row[];
  journals: Journal[];
  api: <T>(
    path: string,
    method?: string,
    body?: unknown,
    headers?: Record<string, string>,
  ) => Promise<T>;
  refresh: () => Promise<void>;
  permissions: string[];
  run: (fn: () => Promise<void>) => Promise<void>;
};
const empty = {
  id: "",
  name: "",
  email: "",
  scopes: [],
  permissions: [],
  role: "leitor",
  active: true,
  revision: 0,
};
const permissionNames: Record<string, string> = {
  "runs.read": "Acompanhar processamentos",
  "runs.create": "Solicitar e agendar edições",
  "policies.write": "Configurar diários e políticas",
  "review.decide": "Aprovar ou rejeitar boletins",
  "history.read": "Consultar o histórico",
  "audit.read": "Consultar a auditoria",
  "users.manage": "Gerenciar usuários",
  "topic.propose": "Propor restrições de pauta",
  "topic.manage": "Gerenciar restrições de pauta",
};
export function Administration({
  page,
  rows,
  journals,
  api,
  refresh,
  permissions,
  run,
}: Props) {
  const rolePage = page === "Papéis";
  const [record, set] = useState<Row>(empty),
    [password, changePassword] = useState(""),
    [roles, setRoles] = useState<Row[]>([]),
    [filter, search] = useState(""),
    [enrollment, setEnrollment] = useState<{
      email: string;
      secret: string;
    } | null>(null);
  useEffect(() => setEnrollment(null), [page]);
  useEffect(() => {
    set(empty);
    changePassword("");
    api<Row[]>("/roles")
      .then(setRoles)
      .catch(() => setRoles([]));
  }, [page, rows]);
  const pick = (r: Row) => {
    set({ ...empty, ...r });
    changePassword("");
    setEnrollment(null);
  };
  const existing = record.revision > 0;
  const roleOptions = roles.map((r) => r.name);
  async function save() {
    const url = rolePage ? "/roles" : "/users";
    const body = rolePage
      ? { name: record.name, permissions: record.permissions }
      : {
          email: record.email,
          name: record.name,
          role: record.role,
          scopes: record.scopes,
          active: record.active,
          ...(password && { password }),
        };
    const result = await api<{ enrollment_secret?: string }>(
      url + (existing ? "/" + (rolePage ? record.name : record.id) : ""),
      existing ? "PATCH" : "POST",
      body,
      existing ? { "If-Match": String(record.revision) } : {},
    );
    await refresh();
    setEnrollment(
      result.enrollment_secret
        ? { email: record.email, secret: result.enrollment_secret }
        : null,
    );
  }
  return (
    <div className="desk">
      <section>
        <div className="section-head">
          <h2>{rolePage ? "Papéis de acesso" : "Equipe"}</h2>
          <span className="tag">
            {rows.length} {rolePage ? "papéis" : "contas"}
          </span>
        </div>
        <label>
          Pesquisar
          <input value={filter} onChange={(e) => search(e.target.value)} />
        </label>
        <button onClick={() => pick(empty)}>
          {rolePage ? "Novo papel" : "Novo usuário"}
        </button>
        {rows
          .filter((r) =>
            (r.name + " " + (r.email ?? ""))
              .toLowerCase()
              .includes(filter.toLowerCase()),
          )
          .map((r) => (
            <button
              className="line"
              key={r.id ?? r.name}
              onClick={() => pick(r)}
            >
              <b>{r.name}</b>
              <small>
                {rolePage
                  ? r.permissions
                      .map((p) => permissionNames[p] ?? p)
                      .join(" · ")
                  : r.email + " · " + (r.active ? "Ativo" : "Bloqueado")}
              </small>
            </button>
          ))}
      </section>
      <section>
        <h2>
          {existing ? "Editar" : "Criar"} {rolePage ? "papel" : "usuário"}
        </h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run(save);
          }}
        >
          <label>
            Nome
            <input
              required
              value={record.name}
              disabled={rolePage && existing}
              onChange={(e) => set({ ...record, name: e.target.value })}
            />
          </label>
          {rolePage ? (
            <fieldset>
              <legend>Permissões</legend>
              {permissions
                .filter((p) => p !== "roles.manage")
                .map((p) => (
                  <label key={p}>
                    <input
                      type="checkbox"
                      checked={record.permissions.includes(p)}
                      onChange={() =>
                        set({
                          ...record,
                          permissions: record.permissions.includes(p)
                            ? record.permissions.filter((x) => x !== p)
                            : [...record.permissions, p],
                        })
                      }
                    />
                    {permissionNames[p] ?? p}
                  </label>
                ))}
            </fieldset>
          ) : (
            <>
              <label>
                E-mail
                <input
                  type="email"
                  required
                  value={record.email}
                  onChange={(e) => set({ ...record, email: e.target.value })}
                />
              </label>
              <label>
                {existing ? "Redefinir senha" : "Senha inicial"}
                <input
                  type="password"
                  minLength={12}
                  required={!existing}
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => changePassword(e.target.value)}
                />
              </label>
              <label>
                Papel
                <select
                  value={record.role}
                  onChange={(e) => set({ ...record, role: e.target.value })}
                >
                  {roleOptions.map((n) => (
                    <option key={n}>{n}</option>
                  ))}
                </select>
              </label>
              <fieldset>
                <legend>Diários autorizados</legend>
                {journals.map((j) => (
                  <label key={j.id}>
                    <input
                      type="checkbox"
                      checked={record.scopes.includes(j.id)}
                      onChange={() =>
                        set({
                          ...record,
                          scopes: record.scopes.includes(j.id)
                            ? record.scopes.filter((x) => x !== j.id)
                            : [...record.scopes, j.id],
                        })
                      }
                    />
                    {j.name}
                  </label>
                ))}
              </fieldset>
              <label>
                Estado
                <select
                  value={record.active ? "ativo" : "bloqueado"}
                  onChange={(e) =>
                    set({ ...record, active: e.target.value === "ativo" })
                  }
                >
                  <option value="ativo">Ativo</option>
                  <option value="bloqueado">Bloqueado</option>
                </select>
              </label>
            </>
          )}
          <button>Salvar</button>
        </form>
        {enrollment && <AuthenticatorSetup {...enrollment} />}
        {rolePage && existing && (
          <button
            onClick={() =>
              run(async () => {
                await api("/roles/" + record.name, "DELETE", undefined, {
                  "If-Match": String(record.revision),
                });
                await refresh();
              })
            }
          >
            Aposentar papel
          </button>
        )}
      </section>
    </div>
  );
}
