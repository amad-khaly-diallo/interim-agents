import type { ReactNode } from "react";
import { errorMessage } from "../api/errors";

export function Loading({ label = "Chargement…" }: { label?: string }) {
  return (
    <p role="status" className="px-4 py-6 text-muted">
      {label}
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-6 text-muted">{children}</p>;
}

interface QueryLike {
  isPending: boolean;
  error: Error | null;
  data: unknown;
  refetch: () => unknown;
}

/** Loading and error states of a query. Data already loaded stays on screen next to the error. */
export function QueryStatus({ query, label }: { query: QueryLike; label?: string }) {
  if (query.error) {
    return (
      <div role="alert" className="m-3 border-l-4 border-alert bg-alert-soft px-4 py-3">
        <p>{errorMessage(query.error)}</p>
        {query.data !== undefined && (
          <p className="text-sm">Les données affichées ne sont peut-être plus à jour.</p>
        )}
        <button type="button" className="link mt-1" onClick={() => void query.refetch()}>
          Réessayer
        </button>
      </div>
    );
  }
  return query.isPending ? <Loading label={label} /> : null;
}

export function TruncatedNotice({ shown }: { shown: number }) {
  return (
    <p className="px-4 py-2 text-sm text-muted">
      Seuls les {shown} premiers éléments ont été lus : la liste est incomplète.
    </p>
  );
}

export function LoadMore({
  query,
}: {
  query: { hasNextPage: boolean; isFetchingNextPage: boolean; fetchNextPage: () => unknown };
}) {
  if (!query.hasNextPage) return null;
  return (
    <div className="border-t border-line p-3">
      <button
        type="button"
        className="btn btn-secondary"
        disabled={query.isFetchingNextPage}
        onClick={() => void query.fetchNextPage()}
      >
        {query.isFetchingNextPage ? "Chargement…" : "Afficher plus ancien"}
      </button>
    </div>
  );
}
