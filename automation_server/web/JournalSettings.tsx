import React, { useEffect, useState } from "react";
type Call = <T>(
  path: string,
  method?: string,
  body?: unknown,
  headers?: Record<string, string>,
) => Promise<T>;
export function Recipients({
  journal,
  api,
  run,
}: {
  journal: string;
  api: Call;
  run: (fn: () => Promise<void>) => Promise<void>;
}) {
  const [addresses, setAddresses] = useState(""),
    [effective, setEffective] = useState<string[]>([]),
    [revision, setRevision] = useState<number | null>(null),
    [saved, setSaved] = useState(false);
  const base = "/journals/" + journal + "/recipients";
  useEffect(() => {
    let current = true;
    run(async () => {
      const r = await api<{
        recipients: string[];
        recipient_version: number;
        effective: { to: string[] };
      }>(base);
      if (current) {
        setAddresses(r.recipients.join("\n"));
        setEffective(r.effective.to);
        setRevision(r.recipient_version);
      }
    });
    return () => {
      current = false;
    };
  }, [base]);
  return (
    <section>
      <h2>Destinatários deste diário</h2>
      <p>{effective.join(", ") || "Nenhum destinatário habilitado."}</p>
      <label>
        Lista comercial de referência, um endereço por linha
        <textarea
          value={addresses}
          onChange={(e) => {
            setSaved(false);
            setAddresses(e.target.value);
          }}
        />
      </label>
      <button
        disabled={revision === null}
        onClick={() =>
          run(async () => {
            const r = await api<{ recipient_version: number }>(
              base,
              "PUT",
              {
                addresses: addresses
                  .split("\n")
                  .map((a) => a.trim())
                  .filter(Boolean),
              },
              { "If-Match": String(revision) },
            );
            setRevision(r.recipient_version);
            setSaved(true);
          })
        }
      >
        Salvar lista de referência
      </button>
      {saved && <p role="status">Lista de referência salva.</p>}
    </section>
  );
}
