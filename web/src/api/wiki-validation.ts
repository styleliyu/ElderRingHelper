export type Row = Record<string, unknown>;
export const fields = (value: unknown, keys: readonly string[]): value is Row =>
  typeof value === "object" && value !== null && !Array.isArray(value)
  && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
export const count = (n: unknown): n is number => typeof n === "number" && Number.isSafeInteger(n) && n >= 0;
export const text = (value: unknown, max = 384): value is string =>
  typeof value === "string" && !!value.trim() && value.length <= max
  && !/[\p{C}<>\\]|[a-z]:\/|:\/\/|file:|(?:^|\s)\/\S|(?:api[_-]?key|token|password|secret)\s*[:=]|[0-9a-f]{32,}/iu.test(value);
export const optional = (value: unknown, max?: number) => value === null || text(value, max);
