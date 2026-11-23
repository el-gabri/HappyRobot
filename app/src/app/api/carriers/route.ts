import { NextRequest, NextResponse } from "next/server";

import { guarded } from "@/lib/desk/route";
import { type Params, twinSelect } from "@/lib/desk/twin";
import type { CarrierRow } from "@/lib/desk/types";

export const dynamic = "force-dynamic";

/** Carrier search: digits match MC numbers by prefix, anything else the legal name. Wildcards are plain text. */
export async function GET(request: NextRequest) {
  return guarded(async () => {
    const q = (request.nextUrl.searchParams.get("q") ?? "").replace(/[*%_]/g, "").trim().slice(0, 60);
    const params: Params = { order: "updated_at.desc", limit: "50" };
    if (/^\d+$/.test(q)) params.mc_number = `like.${q}*`;
    else if (q) params.legal_name = `ilike.*${q}*`;
    const carriers = await twinSelect<CarrierRow>("carriers", params);
    return NextResponse.json({ carriers });
  });
}
