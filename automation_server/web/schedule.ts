export const week = [
  [1, "Seg", "Segunda-feira"],
  [2, "Ter", "Terça-feira"],
  [3, "Qua", "Quarta-feira"],
  [4, "Qui", "Quinta-feira"],
  [5, "Sex", "Sexta-feira"],
  [6, "Sáb", "Sábado"],
  [0, "Dom", "Domingo"],
] as const;
export type Group = { days: number[]; times: string[] };
export const blankGroup = (): Group => ({ days: [1, 2, 3, 4, 5], times: [""] });

function values(field: string, max: number): number[] | null {
  if (field === "*") return Array.from({ length: max + 1 }, (_, i) => i);
  const result = new Set<number>();
  for (const part of field.split(",")) {
    if (!/^\d+(-\d+)?$/.test(part)) return null;
    const [a, b = a] = part.split("-").map(Number);
    if (a > b || b > max) return null;
    for (let i = a; i <= b; i++) result.add(i);
  }
  return [...result].sort((a, b) => a - b);
}

// Keep unusual legacy expressions intact in the advanced editor.
export function readGroups(cron: string[]): Group[] | null {
  if (!cron.length) return [blankGroup()];
  const groups = new Map<string, Group>();
  for (const expr of cron) {
    const fields = expr.trim().split(/\s+/);
    if (fields.length !== 5 || fields[2] !== "*" || fields[3] !== "*")
      return null;
    const minutes = values(fields[0], 59),
      hours = values(fields[1], 23),
      days = values(fields[4], 6);
    if (!minutes || !hours || !days || hours.length * minutes.length > 24)
      return null;
    const key = days.join(",");
    const group = groups.get(key) ?? { days, times: [] };
    for (const h of hours)
      for (const m of minutes) {
        const time = [h, m].map((v) => String(v).padStart(2, "0")).join(":");
        if (!group.times.includes(time)) group.times.push(time);
      }
    group.times.sort();
    groups.set(key, group);
  }
  return [...groups.values()];
}

export function writeGroups(groups: Group[]): string[] {
  const expressions = new Set<string>();
  for (const group of groups) {
    if (!group.days.length)
      throw Error("Selecione ao menos um dia em cada faixa.");
    const days =
      group.days.length === 7 ? "*" : [...group.days].sort().join(",");
    const byMinute = new Map<number, Set<number>>();
    for (const time of group.times) {
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time))
        throw Error("Preencha o horário de cada faixa.");
      const [h, m] = time.split(":").map(Number);
      const hours = byMinute.get(m) ?? new Set();
      hours.add(h);
      byMinute.set(m, hours);
    }
    for (const [m, hours] of byMinute) {
      expressions.add(
        [m, [...hours].sort((a, b) => a - b).join(","), "*", "*", days].join(
          " ",
        ),
      );
    }
  }
  return [...expressions];
}
