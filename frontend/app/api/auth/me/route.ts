import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { backendApiBase } from "@/lib/backend-url";
import { SESSION_COOKIE } from "@/lib/session";

export async function GET() {
  const store = await cookies();
  const token = store.get(SESSION_COOKIE)?.value;
  if (!token) return NextResponse.json({ detail: { message: "Sign in to continue." } }, { status: 401 });
  try {
    const upstream = await fetch(`${backendApiBase()}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` }, cache: "no-store",
    });
    const payload = await upstream.json().catch(() => null);
    const response = NextResponse.json(payload, { status: upstream.status });
    if (upstream.status === 401) response.cookies.set(SESSION_COOKIE, "", { httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", path: "/", maxAge: 0 });
    return response;
  } catch {
    return NextResponse.json({ detail: { message: "The authentication service is unavailable. Try again shortly." } }, { status: 502 });
  }
}
