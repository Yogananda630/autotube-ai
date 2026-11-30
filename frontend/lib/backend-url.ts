export function backendApiBase(): string {
  const configured = (process.env.BACKEND_API_BASE_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api").replace(/\/+$/, "");
  return configured.endsWith("/api") ? configured : `${configured}/api`;
}
