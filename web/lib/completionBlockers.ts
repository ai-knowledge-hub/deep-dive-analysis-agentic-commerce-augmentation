/** The host emits categorized blockers; older readers also received a list. */
export function completionBlockerItems(value: unknown): unknown[] {
  if (Array.isArray(value)) return value;
  if (!value || typeof value !== "object") return [];
  return Object.entries(value).flatMap(([category, items]) =>
    Array.isArray(items) ? items.map((item) => `${category.replaceAll("_", " ")}: ${String(item)}`) : [],
  );
}
