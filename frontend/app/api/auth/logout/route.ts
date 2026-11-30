import { NextResponse } from "next/server";
import { SESSION_COOKIE } from "@/lib/session";

export async function POST(request: Request) {
  const origin = request.headers.get("origin");
  let validOrigin = false;
  try { validOrigin = !!origin && new URL(origin).origin === new URL(request.url).origin; } catch { validOrigin = false; }
  if (!validOrigin) {
    return NextResponse.json({ detail: { message: "Request origin could not be verified." } }, { status: 403 });
  }
  const response = NextResponse.json({ logged_out: true });
  response.cookies.set(SESSION_COOKIE, "", { httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", path: "/", maxAge: 0 });
  return response;
}
