// Every action button posts through sendJson, which never throws: a network failure comes back as an
// error the page can show, so the button's busy state always clears (Plan 3 review).

export const NETWORK_ERROR = "Couldn't reach Carrier Desk. Check your connection, then try again.";

export type SendResult = { ok: true; body: unknown } | { ok: false; status: number | null; error: string };

export async function sendJson(url: string, init: RequestInit): Promise<SendResult> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    return { ok: false, status: null, error: NETWORK_ERROR };
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    return { ok: false, status: response.status, error: (body as { error?: string }).error ?? `Request failed (${response.status}).` };
  }
  return { ok: true, body };
}
