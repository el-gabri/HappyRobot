import "server-only";

import { NextResponse } from "next/server";

import { CarrierApiUnavailable } from "@/lib/desk/carrier-api";
import { type DeskUser, Unauthorized, requireUser, unauthorized } from "@/lib/desk/session";
import { TwinRejected, TwinUnavailable } from "@/lib/desk/twin";

/** A request the route refuses with 400 and a message for the page. */
export class BadRequest extends Error {}

/** A state change that doesn't apply anymore (someone else acted first): 409. */
export class Conflict extends Error {}

/**
 * Every /api route runs through this: 401 without a signed-in user, 400/409 for refusals,
 * and 503 "data unavailable" when Twin or the Carrier Sales API can't be reached.
 */
export async function guarded(run: (user: DeskUser) => Promise<Response>): Promise<Response> {
  let user: DeskUser;
  try {
    user = await requireUser();
  } catch (error) {
    if (error instanceof Unauthorized) return unauthorized();
    throw error;
  }
  try {
    return await run(user);
  } catch (error) {
    if (error instanceof BadRequest) return NextResponse.json({ error: error.message }, { status: 400 });
    if (error instanceof Conflict) return NextResponse.json({ error: error.message }, { status: 409 });
    if (error instanceof TwinUnavailable || error instanceof TwinRejected || error instanceof CarrierApiUnavailable) {
      console.error("desk route:", error.message);
      return NextResponse.json({ error: "data unavailable" }, { status: 503 });
    }
    throw error;
  }
}
