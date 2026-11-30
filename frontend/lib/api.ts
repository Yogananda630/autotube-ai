// Browser requests stay same-origin so the HttpOnly session cookie never enters JS.
export const API_BASE = "/api/backend";

export type ReferenceImage = { filename: string; name: string; size: number; url: string; scene_id?: string | null };

export async function uploadReferenceImage(projectId: string, file: File, sceneId?: string): Promise<ReferenceImage> {
  const query = new URLSearchParams({ filename: file.name });
  if (sceneId) query.set("scene_id", sceneId);
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/images?${query.toString()}`, {
      method: "POST", headers: { "Content-Type": file.type }, body: file, cache: "no-store",
    });
  } catch {
    throw new ApiError("AutoTube API is unavailable. Check your connection and try again.", 0);
  }
  if (!response.ok) throw await apiErrorFromResponse(response, "Image upload failed");
  const payload = await response.json().catch(() => null);
  if (!payload || typeof payload !== "object") throw new ApiError("The AutoTube API returned an invalid image response.", 502, "INVALID_RESPONSE");
  return payload as ReferenceImage;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number, code?: string) { super(message); this.name = "ApiError"; this.status = status; this.code = code; }
  code?: string;
}

function readableError(detail: unknown): string | null {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
  return null;
}

async function apiErrorFromResponse(response: Response, fallback: string): Promise<ApiError> {
  if (response.status === 401) return new ApiError("Your session expired or sign-in is required. Sign in again to continue.", 401, "AUTHENTICATION_REQUIRED");
  if (response.status === 403) return new ApiError("You don't have permission to perform this action.", 403, "FORBIDDEN");
  if (response.status === 404) return new ApiError("This project or resource is no longer available. Refresh and try again.", 404, "RESOURCE_NOT_FOUND");
  if (response.status >= 500) return new ApiError("The AutoTube API encountered a server error. Try again shortly.", response.status, "BACKEND_ERROR");
  const payload = await response.json().catch(() => null);
  return new ApiError(readableError(payload?.detail) || `${fallback} (${response.status}).`, response.status);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(API_BASE + path, { ...init, headers: { ...(init.body ? { "Content-Type": "application/json" } : {}), ...init.headers }, cache: "no-store" });
  } catch {
    throw new ApiError("AutoTube API is unavailable. Check your connection and try again.", 0);
  }
  const contentType = response.headers.get("content-type") || "";
  if (!response.ok) throw await apiErrorFromResponse(response, "Request failed");
  const payload = contentType.includes("application/json") ? await response.json() : null;
  return payload as T;
}

export type Scene = { id: string; number: number; description: string; visual_prompt: string; camera_movement: string; lighting: string; duration_seconds: number; narration: string; clip_available: boolean };
export type Job = { id: string; project_id: string; kind: string; status: string; stage: string; error_code: string | null; error_message: string | null; video_available: boolean; created_at: string };
export type Project = { id: string; title: string; script: string; language: "en" | "te"; aspect_ratio: "16:9" | "9:16" | "1:1"; options: Record<string, boolean>; created_at: string; updated_at: string; scenes: Scene[]; jobs: Job[] };
export type ProjectResponse = { project: Project; summary: string; analysis_mode: string; warning: string | null };
export type Provider = { id?: string; provider_id?: string; label?: string; configured: boolean; available?: boolean; connected?: boolean; ready?: boolean; workflow_configured?: boolean; ffmpeg_available?: boolean; free_tier_eligibility_verified?: boolean; model?: string | null; message: string };
export type User = { id: string; email: string; created_at: string };
export type QuotaUsage = { month_utc: string; quota_limit: number; successful_jobs: number; reserved_jobs: number; remaining_jobs: number };
export type CloudJob = { id: string; project_id: string; provider_id: string; provider_job_id: string | null; status: string; created_at: string; completed_at: string | null; failure_code: string | null; quota_state: string };
