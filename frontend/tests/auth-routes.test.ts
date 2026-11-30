// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

describe("same-origin authentication routes", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("stores the short-lived backend token only in an HttpOnly SameSite cookie", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
      access_token: "backend-jwt-secret", token_type: "bearer", expires_in: 1800,
      user: { id: "user-1", email: "maker@example.com", created_at: "2026-11-30T00:00:00Z" },
    }), { status: 200, headers: { "Content-Type": "application/json" } })));
    const { POST } = await import("@/app/api/auth/login/route");
    const request = new Request("http://localhost/api/auth/login", {
      method: "POST", headers: { Origin: "http://localhost", "Content-Type": "application/json" }, body: JSON.stringify({ email: "maker@example.com", password: "Strong-Password-22" }),
    });
    const response = await POST(request);
    const cookie = response.headers.get("set-cookie") || "";
    const body = await response.json();
    expect(response.status).toBe(200);
    expect(cookie).toContain("autotube_session=");
    expect(cookie).toContain("HttpOnly");
    expect(cookie).toContain("SameSite=lax");
    expect(cookie).toContain("Max-Age=1800");
    expect(JSON.stringify(body)).not.toContain("backend-jwt-secret");
    expect(body.user.email).toBe("maker@example.com");
  });

  it("rejects cross-origin writes and expires the cookie on logout", async () => {
    const { POST: login } = await import("@/app/api/auth/login/route");
    const denied = await login(new Request("http://localhost/api/auth/login", { method: "POST", headers: { Origin: "https://evil.example" } }));
    expect(denied.status).toBe(403);
    const { POST: logout } = await import("@/app/api/auth/logout/route");
    const response = await logout(new Request("http://localhost/api/auth/logout", { method: "POST", headers: { Origin: "http://localhost" } }));
    expect(response.status).toBe(200);
    expect(response.headers.get("set-cookie")).toContain("Max-Age=0");
    expect(await response.json()).toEqual({ logged_out: true });
  });

  it("does not expose the backend login token through the generic API proxy", async () => {
    const { POST } = await import("@/app/api/backend/[...path]/route");
    const request = new Request("http://localhost/api/backend/auth/login", {
      method: "POST", headers: { Origin: "http://localhost", "Content-Type": "application/json" }, body: "{}",
    });
    const response = await POST(request, { params: Promise.resolve({ path: ["auth", "login"] }) });
    expect(response.status).toBe(404);
    expect(await response.json()).toMatchObject({ detail: { message: "Use the same-origin authentication routes." } });
  });
});
