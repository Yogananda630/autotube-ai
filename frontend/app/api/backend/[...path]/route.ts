import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { backendApiBase } from "@/lib/backend-url";
import { SESSION_COOKIE } from "@/lib/session";

type Context = { params: Promise<{ path: string[] }> };

async function proxy(request: Request, context: Context) {
  const method = request.method.toUpperCase();
  if (!["GET", "HEAD"].includes(method)) {
    const origin = request.headers.get("origin");
    let validOrigin = false;
    try { validOrigin = !!origin && new URL(origin).origin === new URL(request.url).origin; } catch { validOrigin = false; }
    if (!validOrigin) {
      return NextResponse.json({ detail: { message: "Request origin could not be verified." } }, { status: 403 });
    }
  }

  const { path } = await context.params;
  if (path[0] === "auth" && ["login", "register"].includes(path[1] || "")) {
    return NextResponse.json({ detail: { message: "Use the same-origin authentication routes." } }, { status: 404 });
  }
  const segments = path.map(segment => encodeURIComponent(segment)).join("/");
  const incoming = new URL(request.url);
  const target = `${backendApiBase()}/${segments}${incoming.search}`;
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  const accept = request.headers.get("accept");
  if (contentType) headers.set("content-type", contentType);
  if (accept) headers.set("accept", accept);
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (token) headers.set("authorization", `Bearer ${token}`);

  try {
    const upstream = await fetch(target, {
      method,
      headers,
      body: method === "GET" || method === "HEAD" ? undefined : await request.arrayBuffer(),
      cache: "no-store",
    });
    const outgoingHeaders = new Headers();
    for (const name of ["content-type", "content-disposition", "cache-control"]) {
      const value = upstream.headers.get(name);
      if (value) outgoingHeaders.set(name, value);
    }
    const response = new NextResponse(upstream.body, { status: upstream.status, headers: outgoingHeaders });
    if (upstream.status === 401) response.cookies.set(SESSION_COOKIE, "", { httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax", path: "/", maxAge: 0 });
    return response;
  } catch {
    return NextResponse.json({ detail: { message: "AutoTube API is unavailable. Try again shortly." } }, { status: 502 });
  }
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
