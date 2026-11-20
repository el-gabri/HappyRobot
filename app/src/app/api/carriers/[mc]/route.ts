import { NextRequest, NextResponse } from "next/server";

import { audit } from "@/lib/desk/audit";
import { isE164, isEmail, maskEmail, maskPhone } from "@/lib/desk/contacts";
import { BadRequest, guarded } from "@/lib/desk/route";
import { twinInsert, twinSelect, twinUpdate } from "@/lib/desk/twin";
import type { BookingRow, CallRow, CarrierRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

const ACTIONS = ["block", "unblock", "set_contact"] as const;
type Action = (typeof ACTIONS)[number];

/** The MC as the API keys it (text.normalize_mc): leading zeros dropped, then 1 to 8 digits. */
async function mcFrom(params: Promise<{ mc: string }>): Promise<string> {
  const { mc } = await params;
  const digits = /^\d+$/.test(mc) ? mc.replace(/^0+/, "") : "";
  if (digits.length < 1 || digits.length > 8) throw new BadRequest("MC numbers are 1 to 8 digits");
  return digits;
}

/** A carrier's profile: the carrier row with its calls and bookings. */
export async function GET(_request: NextRequest, { params }: { params: Promise<{ mc: string }> }) {
  return guarded(async () => {
    const mc = await mcFrom(params);
    const byMc = { mc_number: `eq.${mc}` };
    const [carriers, calls, bookings] = await Promise.all([
      twinSelect<CarrierRow>("carriers", { ...byMc, limit: "1" }),
      twinSelect<CallRow>("calls", { ...byMc, order: "started_at.desc", limit: "50" }),
      twinSelect<BookingRow>("bookings", { ...byMc, order: "created_at.desc", limit: "50" }),
    ]);
    if (carriers.length === 0) return NextResponse.json({ error: "carrier not on record" }, { status: 404 });
    return NextResponse.json({ carrier: carriers[0], calls, bookings });
  });
}

const text = (value: unknown) => (typeof value === "string" ? value.trim() : "");

/**
 * Block, unblock, or set the verified contact. The API reads `carriers` fresh on every verification
 * (spec §7), so the next call already sees the change. Blocking or setting the contact of an MC that
 * hasn't called yet creates its row: the do-not-use list and onboarded contacts must work before the
 * first call. The API fills in the FMCSA details on that call.
 */
export async function POST(request: NextRequest, { params }: { params: Promise<{ mc: string }> }) {
  return guarded(async (user) => {
    const mc = await mcFrom(params);
    const body = (await request.json().catch(() => null)) as Record<string, unknown> | null;
    const action = body?.action as Action;
    if (!ACTIONS.includes(action)) throw new BadRequest("action must be block, unblock or set_contact");

    const stamp = { updated_by: user.email, updated_at: new Date() };
    let patch: Record<string, unknown>;
    let detail: Record<string, unknown> = {};
    if (action === "block") {
      const reason = text(body?.reason).slice(0, 200);
      if (!reason) throw new BadRequest("blocking needs a reason");
      patch = { status: "blocked", block_reason: reason, ...stamp };
      detail = { reason };
    } else if (action === "unblock") {
      patch = { status: "active", block_reason: null, ...stamp };
    } else {
      const email = text(body?.email);
      const phone = text(body?.phone);
      if (!email && !phone) throw new BadRequest("give an email, a phone, or both");
      if (email && !isEmail(email)) throw new BadRequest("that email doesn't look valid");
      if (phone && !isE164(phone)) throw new BadRequest("phones use the international format, e.g. +13125550123");
      // The verified contact is a pair. Once its source is ops_verified the API sends codes to both stored
      // fields, so a field left empty is cleared rather than keeping an unverified census contact.
      patch = { contact_email: email || null, contact_phone: phone || null, contact_source: "ops_verified", ...stamp };
      detail = { ...(email ? { email: maskEmail(email) } : {}), ...(phone ? { phone: maskPhone(phone) } : {}) };
    }

    let created = false;
    const changed = await twinUpdate("carriers", { mc_number: `eq.${mc}` }, patch);
    if (changed === 0) {
      if (action === "unblock") return NextResponse.json({ error: "carrier not on record" }, { status: 404 });
      await twinInsert("carriers", { mc_number: mc, ...patch });
      created = true;
    }
    await audit(user.email, `carrier.${action}`, mc, created ? { ...detail, created } : detail);
    return NextResponse.json({ ok: true, created });
  });
}
