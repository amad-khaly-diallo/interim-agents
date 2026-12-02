import type { ReactNode } from "react";

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
      <title>{`${title} | Interim Agents`}</title>
      <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
      {children !== undefined && <div className="text-sm text-muted">{children}</div>}
    </header>
  );
}

export function SectionTitle({ children, aside }: { children: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4">
      <h2 className="text-lg font-bold">{children}</h2>
      {aside}
    </div>
  );
}
