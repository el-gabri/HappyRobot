import "server-only";

import { NextResponse } from "next/server";
import { getCurrentUser } from "@/lib/auth";

export class Unauthorized extends Error {}

export type DeskUser = { email: string; name: string };

/** The signed-in HappyRobot user, for route handlers (pages are guarded by the middleware). */
export async function requireUser(): Promise<DeskUser> {
  const user = await getCurrentUser();
  if (!user?.email) throw new Unauthorized();
  const name = [user.first_name, user.last_name].filter(Boolean).join(" ").trim();
  return { email: user.email, name: name || user.email };
}

/** The 401 the template's middleware also returns for /api routes. */
export function unauthorized(): NextResponse {
  return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
}
