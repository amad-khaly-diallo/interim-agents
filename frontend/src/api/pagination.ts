/** The API caps every list at 200 items and never returns a total. */
export const API_MAX_LIMIT = 200;
const MAX_PAGES = 5;

export interface Collection<T> {
  items: T[];
  /** True when the reading stopped before the end: `items.length` is then only a minimum. */
  truncated: boolean;
}

export function uniqueById<T extends { id: number }>(items: T[]): T[] {
  return [...new Map(items.map((item) => [item.id, item])).values()];
}

/** Reads pages until a short one, up to MAX_PAGES. Rows may shift between two pages: deduped. */
export async function fetchCollection<T extends { id: number }>(
  fetchPage: (page: { limit: number; offset: number }) => Promise<T[]>,
): Promise<Collection<T>> {
  const items: T[] = [];
  for (let page = 0; page < MAX_PAGES; page++) {
    const rows = await fetchPage({ limit: API_MAX_LIMIT, offset: page * API_MAX_LIMIT });
    items.push(...rows);
    if (rows.length < API_MAX_LIMIT) return { items: uniqueById(items), truncated: false };
  }
  return { items: uniqueById(items), truncated: true };
}

export function formatCount(collection: Collection<unknown>): string {
  return `${collection.items.length}${collection.truncated ? "+" : ""}`;
}
