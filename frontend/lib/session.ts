import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { backendApiBase } from "@/lib/backend-url";

export type SessionUser = { id: string; email: string; created_at: string };
export const SESSION_COOKIE = "autotube_session";

export async function getCurrentUser(): Promise<SessionUser | null> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return null;
  try {
    const response = await fetch(`${backendApiBase()}/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!response.ok) return null;
    return await response.json() as SessionUser;
  } catch {
    return null;
  }
}

export async function requireUser(nextPath: string): Promise<SessionUser> {
  const user = await getCurrentUser();
  if (!user) redirect(`/login?next=${encodeURIComponent(nextPath)}`);
  return user;
}
