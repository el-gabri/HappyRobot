import { vi } from "vitest";

export type SentRequest = { url: string; init: RequestInit };

/** Replace fetch with one that records each request and answers every call with `body` (JSON). */
export function stubFetch(status: number, body: unknown): SentRequest[] {
  const sent: SentRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string | URL, init: RequestInit = {}) => {
      sent.push({ url: String(url), init });
      return new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      });
    })
  );
  return sent;
}

/** Replace fetch with one that answers each request with whatever `route` returns for it. */
export function stubFetchBy(
  route: (url: string, init: RequestInit) => { status: number; body: unknown }
): SentRequest[] {
  const sent: SentRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string | URL, init: RequestInit = {}) => {
      sent.push({ url: String(url), init });
      const { status, body } = route(String(url), init);
      return new Response(JSON.stringify(body), {
        status,
        headers: { "content-type": "application/json" },
      });
    })
  );
  return sent;
}

/** The SQL statement a request to the Twin REST API carried. */
export function sqlOf(request: SentRequest): string {
  return (JSON.parse(String(request.init.body)) as { sql: string }).sql;
}
