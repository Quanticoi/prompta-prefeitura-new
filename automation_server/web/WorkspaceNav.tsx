import React from "react";
import {
  Activity,
  Archive,
  BookOpenCheck,
  LayoutDashboard,
  Settings2,
  ShieldCheck,
  SquarePlay,
} from "lucide-react";
export const settingsPages = [
  "Agendamentos",
  "Destinatários",
  "Políticas",
  "Restrições de pauta",
  "Consumo",
];
export const adminPages = ["Usuários", "Papéis", "Auditoria", "Guardrails"];
export const operations = [
  { name: "Painel principal", icon: LayoutDashboard },
  { name: "Processar edição", icon: SquarePlay },
  { name: "Processamentos", icon: Activity },
  { name: "Mesa de aprovação", icon: BookOpenCheck },
  { name: "Histórico", icon: Archive },
];
export const groups = [
  { name: "Configurações", pages: settingsPages, icon: Settings2 },
  { name: "Administração", pages: adminPages, icon: ShieldCheck },
];
export function Sidebar({
  page,
  allowed,
  navigate,
  close,
}: {
  page: string;
  allowed: (p: string) => boolean;
  navigate: (p: string) => void;
  close: () => void;
}) {
  function select(p: string) {
    navigate(p);
    close();
  }
  return (
    <nav aria-label="Navegação principal">
      <span className="nav-label">Área de trabalho</span>
      {operations
        .filter((o) => allowed(o.name))
        .map(({ name, icon: Icon }) => (
          <button
            key={name}
            aria-current={page === name ? "page" : undefined}
            onClick={() => select(name)}
          >
            <Icon size={18} />
            {name}
          </button>
        ))}
      {groups.some((g) => g.pages.some(allowed)) && (
        <span className="nav-label">Gestão</span>
      )}
      {groups.map(({ name, pages, icon: Icon }) => {
        const first = pages.find(allowed);
        return (
          first && (
            <button
              key={name}
              aria-current={pages.includes(page) ? "page" : undefined}
              onClick={() => select(first)}
            >
              <Icon size={18} />
              {name}
            </button>
          )
        );
      })}
    </nav>
  );
}
