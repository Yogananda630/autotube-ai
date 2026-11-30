import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import AuthForm from "@/components/auth-form";
import DashboardApp from "@/components/dashboard-app";
import { api, type CloudJob, type Project, type QuotaUsage, type User } from "@/lib/api";

const { replace, refresh, redirect, cookies, apiMock } = vi.hoisted(() => ({
  replace: vi.fn(), refresh: vi.fn(), redirect: vi.fn(), cookies: vi.fn(), apiMock: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, refresh }),
  useSearchParams: () => new URLSearchParams(),
  redirect: (url: string) => redirect(url),
}));
vi.mock("next/headers", () => ({ cookies }));
vi.mock("@/lib/api", () => ({ API_BASE: "/api/backend", api: apiMock }));

const user: User = { id: "user-1", email: "maker@example.com", created_at: "2026-11-30T00:00:00Z" };
const project: Project = { id: "project-1", title: "My story", script: "", language: "en", aspect_ratio: "16:9", options: {}, created_at: "2026-11-30T00:00:00Z", updated_at: "2026-11-30T00:00:00Z", scenes: [], jobs: [] };
const usage: QuotaUsage = { month_utc: "2026-11", quota_limit: 2, successful_jobs: 1, reserved_jobs: 0, remaining_jobs: 1 };

function response(payload: unknown, status = 200) { return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } }); }

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
beforeEach(() => {
  replace.mockReset(); refresh.mockReset(); redirect.mockReset(); cookies.mockReset(); apiMock.mockReset();
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    if (String(input) === "/api/auth/me") return response(user);
    if (String(input) === "/api/auth/logout") return response({ logged_out: true });
    if (String(input) === "/api/auth/login") return response({ user, expires_in: 1800 });
    if (String(input) === "/api/auth/register") return response(user, 201);
    return response({ detail: { message: "Unexpected request" } }, 404);
  }));
});

describe("account pages", () => {
  it("validates registration fields before calling the backend and reports success", async () => {
    const userActions = userEvent.setup();
    render(<AuthForm mode="register"/>);
    await userActions.type(screen.getByLabelText("Email"), "maker@example.com");
    await userActions.type(screen.getByLabelText("Password"), "Strong-Password-22");
    await userActions.type(screen.getByLabelText("Confirm password"), "Different-Password-22");
    await userActions.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByRole("alert").textContent).toContain("do not match");
    expect(fetch).not.toHaveBeenCalled();
    await userActions.clear(screen.getByLabelText("Confirm password"));
    await userActions.type(screen.getByLabelText("Confirm password"), "Strong-Password-22");
    await userActions.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("status")).toHaveProperty("textContent", expect.stringContaining("account is ready"));
    expect(fetch).toHaveBeenCalledWith("/api/auth/register", expect.objectContaining({ method: "POST" }));
  });

  it("displays invalid credentials and signs in without exposing the token to browser storage", async () => {
    const fetchMock = vi.mocked(fetch);
    fetchMock.mockImplementation(async input => String(input) === "/api/auth/login"
      ? response({ detail: { code: "INVALID_CREDENTIALS", message: "Email or password is incorrect." } }, 401)
      : response(user));
    const userActions = userEvent.setup();
    const { rerender } = render(<AuthForm mode="login"/>);
    await userActions.type(screen.getByLabelText("Email"), "maker@example.com");
    await userActions.type(screen.getByLabelText("Password"), "Bad-Password-22");
    await userActions.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("Email or password is incorrect"));
    fetchMock.mockImplementation(async input => String(input) === "/api/auth/login" ? response({ user, expires_in: 1800 }) : response(user));
    await userActions.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(localStorage.getItem("autotube_session")).toBeNull();
    expect(localStorage.getItem("access_token")).toBeNull();
    rerender(<AuthForm mode="login"/>);
    expect(refresh).toHaveBeenCalled();
  });

  it("keeps a server-cookie session across dashboard loads and shows profile, quota, owned projects and empty history", async () => {
    apiMock.mockImplementation(async (path: string) => {
      if (path === "/projects") return [project];
      if (path === "/auth/usage") return usage;
      if (path === "/video/cloud/job-records") return [] as CloudJob[];
      if (path === "/providers") return { video_cloud: { configured: false, available: false, message: "Free cloud video generation is disabled." } };
      throw new Error(`Unexpected endpoint ${path}`);
    });
    render(<DashboardApp initialUser={user}/>);
    expect((await screen.findAllByText("maker@example.com")).length).toBeGreaterThan(0);
    expect(await screen.findByText("My story")).toBeTruthy();
    expect(await screen.findByText("1")).toBeTruthy();
    expect(await screen.findByText("No generation jobs yet.")).toBeTruthy();
    expect(screen.getByText(/Cloud video generation: unavailable/)).toBeTruthy();
    expect(fetch).toHaveBeenCalledWith("/api/auth/me", { cache: "no-store" });
  });

  it("clears the session on logout", async () => {
    apiMock.mockImplementation(async (path: string) => path === "/projects" ? [] : path === "/auth/usage" ? usage : path === "/video/cloud/job-records" ? [] : { video_cloud: { configured: false, available: false, message: "disabled" } });
    const userActions = userEvent.setup();
    render(<DashboardApp initialUser={user}/>);
    await userActions.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(fetch).toHaveBeenCalledWith("/api/auth/logout", expect.objectContaining({ method: "POST" }));
  });

  it("shows backend unavailable errors instead of fake dashboard data", async () => {
    apiMock.mockRejectedValue(new Error("AutoTube API is unavailable."));
    render(<DashboardApp initialUser={user}/>);
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("AutoTube API is unavailable"));
    expect(screen.queryByText("No generation jobs yet.")).toBeNull();
  });

  it("protects studio routes by redirecting when no signed-in cookie exists", async () => {
    cookies.mockResolvedValue({ get: () => undefined });
    redirect.mockImplementation((url: string) => { throw new Error(`redirect:${url}`); });
    const { requireUser } = await import("@/lib/session");
    await expect(requireUser("/studio")).rejects.toThrow("redirect:/login?next=%2Fstudio");
  });
});
