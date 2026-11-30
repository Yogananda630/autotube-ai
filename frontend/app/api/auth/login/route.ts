import { NextResponse } from "next/server";
import { backendApiBase } from "@/lib/backend-url";
import { SESSION_COOKIE } from "@/lib/session";

function sameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  try { return !!origin && new URL(origin).origin === new URL(request.url).origin; }
  catch { return false; }
}

export async function POST(request: Request) {
  if (!sameOrigin(request)) return NextResponse.json({ detail: { message: "Request origin could not be verified." } }, { status: 403 });
  try {
    const upstream = await fetch(`${backendApiBase()}/auth/login`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: await request.text(), cache: "no-store",
    });
    const payload = await upstream.json().catch(() => null);
    if (!upstream.ok) return NextResponse.json(payload, { status: upstream.status });
    if (typeof payload?.access_token !== "string" || payload?.token_type !== "bearer" || !Number.isFinite(payload?.expires_in) || !payload?.user?.id || !payload?.user?.email) {
      return NextResponse.json({ detail: { message: "The authentication service returned an invalid session." } }, { status: 502 });
    }
    const response = NextResponse.json({ user: payload.user, expires_in: payload.expires_in });
    response.cookies.set(SESSION_COOKIE, payload.access_token, {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      maxAge: payload.expires_in,
    });
    return response;
  } catch {
    return NextResponse.json({ detail: { message: "The authentication service is unavailable. Try again shortly." } }, { status: 502 });
  }
}
