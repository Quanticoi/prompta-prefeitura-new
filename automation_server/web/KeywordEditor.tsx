import React, { useState } from "react";
type Rule = {
  id: string;
  term: string;
  weight: number;
  category: string;
  context: string[];
};
export function KeywordEditor({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  const [search, filter] = useState("");
  const rules: Rule[] = JSON.parse(value);
  const save = (list: Rule[]) => onChange(JSON.stringify(list));
  function update(id: string, change: Partial<Rule>) {
    save(rules.map((r) => (r.id === id ? { ...r, ...change } : r)));
  }
  return (
    <fieldset>
      <legend>Palavras-chave ({rules.length})</legend>
      <label>
        Filtrar palavras
        <input value={search} onChange={(e) => filter(e.target.value)} />
      </label>
      <div className="scroll rules">
        <table>
          <thead>
            <tr>
              <th>Termo</th>
              <th>Peso</th>
              <th>Categoria ou tipo</th>
              <th>Ação</th>
            </tr>
          </thead>
          <tbody>
            {rules
              .filter((r) =>
                r.term.toLowerCase().includes(search.toLowerCase()),
              )
              .map((r) => (
                <tr key={r.id}>
                  <td>
                    <input
                      aria-label={"Termo " + r.id}
                      value={r.term}
                      onChange={(e) => update(r.id, { term: e.target.value })}
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      step="any"
                      aria-label={"Peso " + r.id}
                      value={r.weight}
                      onChange={(e) =>
                        update(r.id, { weight: Number(e.target.value) })
                      }
                    />
                  </td>
                  <td>
                    <input
                      aria-label={"Categoria " + r.id}
                      value={r.category}
                      onChange={(e) =>
                        update(r.id, { category: e.target.value })
                      }
                    />
                  </td>
                  <td>
                    <button
                      onClick={() => save(rules.filter((x) => x.id !== r.id))}
                    >
                      Remover
                    </button>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      <button
        onClick={() => {
          filter("");
          save([
            {
              id: crypto.randomUUID(),
              term: "",
              weight: 1,
              category: "",
              context: [],
            },
            ...rules,
          ]);
        }}
      >
        Adicionar termo
      </button>
    </fieldset>
  );
}
