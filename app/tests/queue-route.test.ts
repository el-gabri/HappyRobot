import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ getCurrentUser: vi.fn() }));

import { GET as listQueue } from "@/app/api/queue/route";
import { POST as act } from "@/app/api/queue/[id]/route";
import { getCurrentUser } from "@/lib/auth";
import type { HandoffRow } from "@/lib/desk/types";
import { sqlOf, stubFetchBy } from "./helpers/fetch";

const HANDOFF_ID = "7144d7c4-dccb-440b-bee6-b4e127f7b813";

function handoff(overrides: Partial<HandoffRow>): HandoffRow {
  return {
    handoff_id: HANDOFF_ID,
    kind: "booking_confirmation",
    call_id: "run-1",
    load_id: "LD01195",
    mc_number: "133655",
    carrier_name: "SCHNEIDER NATIONAL CARRIERS INC",
    agreed_rate: 902,
    booking_ref: "NT9L07Y0YI5ONG93",
    status: "waiting",
    rep_name: "Dana Whitfield",
    notes: null,
    created_at: "2026-11-20T14:03:38.000Z",
    accepted_at: null,
    completed_at: null,
    ...overrides,
  };
}

/** Twin as the routes see it: one handoff row; updates report `updated` rows changed. */
function twin(row: HandoffRow | null, updated = 1) {
  return stubFetchBy((_, init) => {
    const sql = JSON.parse(String(init.body)).sql as string;
    if (sql.startsWith("select") && sql.includes("from handoffs")) return { status: 200, body: { rows: row ? [row] : [] } };
    if (sql.startsWith("update handoffs")) return { status: 200, body: { rows: Array.from({ length: updated }, () => ({ updated: 1 })) } };
    return { status: 200, body: { rows: [] } };
  });
}

const post = (body: unknown, id = HANDOFF_ID) =>
  act(new NextRequest(`http://localhost/api/queue/${id}`, { method: "POST", body: JSON.stringify(body) }), {
    params: Promise.resolve({ id }),
  });

const writes = (sent: { init: RequestInit }[]) =>
  sent.map((request) => sqlOf(request as never)).filter((sql) => !sql.startsWith("select"));

beforeEach(() => {
  vi.stubEnv("HR_PLATFORM_URL", "https://platform.example.test");
  vi.stubEnv("TWIN_API_KEY", "twin-key");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-20T15:00:00Z"));
  vi.mocked(getCurrentUser).mockResolvedValue({ sub: "u1", email: "rep@example.com", first_name: "Rae", last_name: "Rep" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.mocked(getCurrentUser).mockReset();
});

describe("POST /api/queue/[id]", () => {
  it("refuses a release without a reason, writing nothing", async () => {
    const sent = twin(handoff({}));
    const response = await post({ action: "release", from: "waiting" });
    expect(response.status).toBe(400);
    expect(writes(sent)).toEqual([]);
  });

  it("answers 409 and writes nothing when the move doesn't apply anymore", async () => {
    const sent = twin(handoff({ status: "completed" }));
    const response = await post({ action: "confirm", from: "completed" });
    expect(response.status).toBe(409);
    expect(writes(sent)).toEqual([]);
  });

  it("answers 409 when someone else changed the handoff first", async () => {
    const sent = twin(handoff({ status: "accepted" }), 0);
    const response = await post({ action: "confirm", from: "accepted" });
    expect(response.status).toBe(409);
    // The booking stamp (it only fills an empty confirmed_by) and the conditional update, which matched nothing.
    expect(writes(sent)).toHaveLength(2);
    expect(writes(sent).some((sql) => sql.includes("ops_audit") || sql.includes("call_events"))).toBe(false);
  });

  it("accepting assigns the signed-in rep", async () => {
    const sent = twin(handoff({ status: "waiting" }));
    expect((await post({ action: "accept", from: "waiting" })).status).toBe(200);
    expect(writes(sent)[0]).toBe(
      "update handoffs set status = 'accepted', accepted_at = '2026-11-20T15:00:00.000Z', rep_name = 'Rae Rep'" +
        ` where handoff_id = '${HANDOFF_ID}' and status = 'waiting' returning 1 as updated`
    );
  });

  it("confirming a booking stamps the booking first, then completes the handoff with who did it", async () => {
    const sent = twin(handoff({ status: "accepted", rep_name: "Rae Rep" }));
    expect((await post({ action: "confirm", from: "accepted" })).status).toBe(200);
    const [booking, update, timeline, audit] = writes(sent);
    // Stamped before the handoff closes, so a confirm that fails halfway can simply be retried.
    expect(booking).toBe(
      "update bookings set confirmed_at = '2026-11-20T15:00:00.000Z', confirmed_by = 'rep@example.com'" +
        " where booking_ref = 'NT9L07Y0YI5ONG93' and confirmed_at is null returning 1 as updated"
    );
    expect(update).toBe(
      "update handoffs set status = 'completed', completed_at = '2026-11-20T15:00:00.000Z'," +
        " notes = 'Confirmed by rep@example.com'" +
        ` where handoff_id = '${HANDOFF_ID}' and status = 'accepted' returning 1 as updated`
    );
    expect(timeline).toContain("'run-1', '2026-11-20T15:00:00.000Z', 'handoff_confirmed', 'ops'");
    expect(timeline).toContain('"by":"rep@example.com"');
    expect(audit).toContain("'rep@example.com', 'handoff.confirm', '7144d7c4-dccb-440b-bee6-b4e127f7b813'");
  });

  it("releasing records the reason on the handoff", async () => {
    const sent = twin(handoff({ status: "accepted", notes: "Carrier asked for a morning slot" }));
    expect((await post({ action: "release", reason: "Load covered by phone", from: "accepted" })).status).toBe(200);
    expect(writes(sent)[0]).toContain(
      "notes = 'Carrier asked for a morning slot · Released by rep@example.com: Load covered by phone'"
    );
  });

  it("refuses an unknown action, a non-uuid id, and a signed-out user", async () => {
    twin(handoff({}));
    expect((await post({ action: "delete" })).status).toBe(400);
    expect((await post({ action: "accept" }, "not-a-uuid")).status).toBe(400);
    vi.mocked(getCurrentUser).mockResolvedValue(null);
    expect((await post({ action: "accept" })).status).toBe(401);
  });

  it("answers 404 for a handoff that doesn't exist", async () => {
    twin(null);
    expect((await post({ action: "accept", from: "waiting" })).status).toBe(404);
  });

  it("answers 409, writing nothing, when the page showed an older status than Twin has", async () => {
    // Rep A accepted it; rep B's page, up to 7 s old, still shows "waiting" and B clicks Release.
    const sent = twin(handoff({ status: "accepted", rep_name: "Ana A" }));
    const response = await post({ action: "release", reason: "dupe", from: "waiting" });
    expect(response.status).toBe(409);
    expect(writes(sent)).toEqual([]);
  });

  it("needs the status the page showed", async () => {
    const sent = twin(handoff({}));
    expect((await post({ action: "accept" })).status).toBe(400);
    expect((await post({ action: "accept", from: "maybe" })).status).toBe(400);
    expect(sent).toHaveLength(0);
  });
});

describe("GET /api/queue", () => {
  it("lists open handoffs of calls in the chosen environments, booking confirmations first", async () => {
    stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.includes("from handoffs")) {
        return {
          status: 200,
          body: {
            rows: [
              handoff({ handoff_id: "cb", kind: "callback", call_id: "run-p2", created_at: "2026-11-20T09:00:00.000Z" }),
              handoff({ handoff_id: "dev", call_id: "run-d", created_at: "2026-11-20T08:00:00.000Z" }),
              handoff({ handoff_id: "bk", call_id: "run-p1", created_at: "2026-11-20T10:00:00.000Z" }),
            ],
          },
        };
      }
      return {
        status: 200,
        body: {
          rows: [
            { call_id: "run-p1", environment: "production" },
            { call_id: "run-p2", environment: "production" },
            { call_id: "run-d", environment: "development" },
          ],
        },
      };
    });
    const body = await (await listQueue(new NextRequest("http://localhost/api/queue"))).json();
    expect(body.handoffs.map((row: HandoffRow) => row.handoff_id)).toEqual(["bk", "cb"]);
  });

  it("looks at every open handoff before filtering by environment, so old ones can't crowd out a new one", async () => {
    // 500 old development handoffs must not push a new production one out of the list.
    stubFetchBy((_, init) => {
      const sql = JSON.parse(String(init.body)).sql as string;
      if (sql.includes("from handoffs")) {
        const rows = sql.includes("offset 500")
          ? [handoff({ handoff_id: "prod", call_id: "run-p", created_at: "2026-11-20T12:00:00.000Z" })]
          : Array.from({ length: 500 }, (_, i) => handoff({ handoff_id: `dev${i}`, call_id: "run-d" }));
        return { status: 200, body: { rows } };
      }
      return {
        status: 200,
        body: { rows: [{ call_id: "run-d", environment: "development" }, { call_id: "run-p", environment: "production" }] },
      };
    });
    const body = await (await listQueue(new NextRequest("http://localhost/api/queue"))).json();
    expect(body.handoffs.map((row: HandoffRow) => row.handoff_id)).toEqual(["prod"]);
  });
});
