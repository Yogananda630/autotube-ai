import { NextResponse } from "next/server";
import { backendApiBase } from "@/lib/backend-url";

function sameOrigin(request: Request): boolean {
  const origin = request.headers.get("origin");
  try { return !!origin && new URL(origin).origin === new URL(request.url).origin; }
  catch { return false; }
}

export async function POST(request: Request) {
  if (!sameOrigin(request)) return NextResponse.json({ detail: { message: "Request origin could not be verified." } }, { status: 403 });
  try {
    const upstream = await fetch(`${backendApiBase()}/auth/register`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: await request.text(), cache: "no-store",
    });
    const payload = await upstream.json().catch(() => null);
    return NextResponse.json(payload, { status: upstream.status });
  } catch {
    return NextResponse.json({ detail: { message: "The account service is unavailable. Try again shortly." } }, { status: 502 });
  }
}
