import "server-only";

import { getServerEnv, getTwinEnvironment } from "@/lib/env";
import { TABLES, type Table } from "@/lib/desk/types";

// Twin through its REST API (/twin/sql), authenticated with the app's own key (TWIN_API_KEY).
// The org's Twin gateway would be the usual path for Apps, but it can't be deployed in this
// workspace (Plan 3 Task 1 Ruling). Callers use PostgREST-style parameters, so switching back
// to the gateway only changes this file. Every statement is built here: table and column names
// must pass IDENT and the table list, and every value goes through literal().

export class TwinUnavailable extends Error {}

export class TwinRejected extends Error {
  constructor(
    readonly status: number,
    message: string
  ) {
    super(message);
  }
}

const IDENT = /^[a-z_][a-z0-9_]*$/;
/** Twin's REST API returns at most this many rows per request (its limits.maxRows). */
const PAGE = 500;
/** twinSelectAll refuses a view this large rather than paging on (a guard, not a page size). */
const MAX_ROWS = 5000;
const TIMEOUT_MS = 8000;
const COMPARISONS: Record<string, string> = { eq: "=", neq: "<>", gt: ">", gte: ">=", lt: "<", lte: "<=" };

function table(name: string): Table {
  if (!(TABLES as readonly string[]).includes(name)) {
    throw new Error(`table not allowed: ${name}`);
  }
  return name as Table;
}

function ident(name: string): string {
  if (!IDENT.test(name)) {
    throw new Error(`unsafe column name: ${name}`);
  }
  return name;
}

/** A quoted SQL literal. Postgres converts it to the column's type (int, bool, timestamp, jsonb, uuid). */
function literal(value: unknown): string {
  if (value === null || value === undefined) return "null";
  let text: string;
  if (value instanceof Date) {
    text = value.toISOString();
  } else if (typeof value === "object") {
    text = JSON.stringify(value);
  } else if (typeof value === "number") {
    if (!Number.isFinite(value)) throw new Error(`not a finite number: ${value}`);
    text = String(value);
  } else {
    text = String(value);
  }
  if (text.includes("\u0000")) throw new Error("NUL in a value");
  return `'${text.replace(/'/g, "''")}'`;
}

/** One PostgREST-style filter ("eq.x", "in.(a,b)", "is.null", "ilike.*x*") as a SQL condition. */
function condition(column: string, expression: string): string {
  const dot = expression.indexOf(".");
  const op = dot < 0 ? "" : expression.slice(0, dot);
  const arg = dot < 0 ? "" : expression.slice(dot + 1);
  const col = ident(column);
  if (op in COMPARISONS) return `${col} ${COMPARISONS[op]} ${literal(arg)}`;
  if (op === "in" && arg.startsWith("(") && arg.endsWith(")")) {
    const items = arg.slice(1, -1).split(",").filter((item) => item !== "");
    if (items.length === 0) throw new Error(`empty in filter on ${column}`);
    return `${col} in (${items.map(literal).join(", ")})`;
  }
  if (op === "like" || op === "ilike") return `${col} ${op} ${literal(arg.replace(/\*/g, "%"))}`;
  if (op === "is" && ["null", "true", "false"].includes(arg)) return `${col} is ${arg}`;
  throw new Error(`unsupported filter on ${column}: ${op || expression}`);
}

/** PostgREST-style parameters; a list gives several filters on one column (AND), like a repeated parameter. */
export type Params = Record<string, string | string[]>;

function whereClause(filters: Params): string {
  const conditions = Object.entries(filters).flatMap(([column, expressions]) =>
    (Array.isArray(expressions) ? expressions : [expressions]).map((expression) => condition(column, expression))
  );
  return conditions.length ? ` where ${conditions.join(" and ")}` : "";
}

const single = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

function selectStatement(name: string, params: Params, offset = 0): string {
  const { select: selectParam, order: orderParam, limit: limitParam, ...filters } = params;
  const select = single(selectParam);
  const order = single(orderParam);
  const limit = single(limitParam);
  const columns = select ? select.split(",").map((column) => ident(column.trim())).join(", ") : "*";
  let sql = `select ${columns} from ${table(name)}${whereClause(filters)}`;
  if (order) {
    const terms = order.split(",").map((term) => {
      const [column, direction = "asc"] = term.trim().split(".");
      if (direction !== "asc" && direction !== "desc") throw new Error(`unsafe order direction: ${term}`);
      return `${ident(column)} ${direction}`;
    });
    sql += ` order by ${terms.join(", ")}`;
  }
  let rows = PAGE;
  if (limit !== undefined) {
    if (!/^\d+$/.test(limit)) throw new Error(`unsafe limit: ${limit}`);
    rows = Math.min(Number(limit), PAGE);
  }
  return `${sql} limit ${rows}${offset > 0 ? ` offset ${offset}` : ""}`;
}

async function runSql(sql: string): Promise<Record<string, unknown>[]> {
  const key = process.env.TWIN_API_KEY?.trim();
  const { platformUrl } = getServerEnv();
  if (!key || !platformUrl) {
    throw new TwinUnavailable("Twin is not configured (TWIN_API_KEY and HR_PLATFORM_URL).");
  }
  let response: Response;
  try {
    response = await fetch(`${platformUrl.replace(/\/$/, "")}/api/v2/twin/sql`, {
      method: "POST",
      headers: {
        authorization: `Bearer ${key}`,
        "content-type": "application/json",
        "x-twin-environment": getTwinEnvironment(),
      },
      body: JSON.stringify({ sql }),
      cache: "no-store",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (error) {
    throw new TwinUnavailable(`Twin request failed: ${error instanceof Error ? error.name : "error"}`);
  }
  if (response.status >= 500) throw new TwinUnavailable(`Twin answered ${response.status}.`);
  if (!response.ok) throw new TwinRejected(response.status, `Twin refused the request (${response.status}).`);
  const body = (await response.json()) as {
    rows?: Record<string, unknown>[];
    truncated?: boolean;
    truncationReason?: string | null;
  };
  // A cut-short answer would make every count on the page quietly wrong: refuse it instead.
  if (body.truncated) throw new TwinRejected(413, `Twin cut the answer short (${body.truncationReason ?? "limit"}).`);
  return body.rows ?? [];
}

/**
 * Rows of one table, filtered with PostgREST-style parameters (select, order, limit, column=op.value).
 * One request, so at most 500 rows: use twinSelectAll when a page needs every row in a window.
 */
export async function twinSelect<T>(name: Table, params: Params): Promise<T[]> {
  return (await runSql(selectStatement(name, params))) as T[];
}

/**
 * Every matching row, 500 per request. Needs an order so pages don't overlap; any limit is ignored.
 * Refuses a view of 5000 rows or more instead of paging on.
 */
export async function twinSelectAll<T>(name: Table, params: Params): Promise<T[]> {
  if (!single(params.order)) throw new Error("twinSelectAll needs an order, so pages can't overlap");
  const rows: T[] = [];
  for (let offset = 0; ; offset += PAGE) {
    const page = (await runSql(selectStatement(name, { ...params, limit: String(PAGE) }, offset))) as T[];
    rows.push(...page);
    if (page.length < PAGE) return rows;
    if (rows.length >= MAX_ROWS) throw new TwinRejected(413, `${MAX_ROWS} rows or more for one view.`);
  }
}

/** Insert one row. Null and undefined values are left out (the column default or NULL applies). */
export async function twinInsert(name: Table, row: Record<string, unknown>): Promise<void> {
  const entries = Object.entries(row).filter(([, value]) => value !== null && value !== undefined);
  const columns = entries.map(([column]) => ident(column)).join(", ");
  const values = entries.map(([, value]) => literal(value)).join(", ");
  await runSql(`insert into ${table(name)} (${columns}) values (${values})`);
}

/** Update the rows matching every filter in `match`; returns how many changed (0 = none matched). */
export async function twinUpdate(
  name: Table,
  match: Params,
  patch: Record<string, unknown>
): Promise<number> {
  if (Object.keys(match).length === 0) throw new Error("an update needs a match");
  const assignments = Object.entries(patch)
    .map(([column, value]) => `${ident(column)} = ${literal(value)}`)
    .join(", ");
  const rows = await runSql(`update ${table(name)} set ${assignments}${whereClause(match)} returning 1 as updated`);
  return rows.length;
}
