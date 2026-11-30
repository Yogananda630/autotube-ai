"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, Clapperboard, Film, FolderOpen, LogOut, RefreshCw } from "lucide-react";
import { api, type CloudJob, type Project, type Provider, type QuotaUsage, type User } from "@/lib/api";

type CloudProviderStatus = { configured?: boolean; available?: boolean; free_tier_eligibility_verified?: boolean; message?: string };

export default function DashboardApp({ initialUser }: { initialUser: User }) {
  const router = useRouter();
  const [user, setUser] = useState(initialUser);
  const [projects, setProjects] = useState<Project[]>([]);
  const [usage, setUsage] = useState<QuotaUsage | null>(null);
  const [jobs, setJobs] = useState<CloudJob[]>([]);
  const [cloud, setCloud] = useState<CloudProviderStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function refresh() {
    setLoading(true); setError("");
    try {
      const [sessionResponse, nextProjects, nextUsage, nextJobs, providers] = await Promise.all([
        fetch("/api/auth/me", { cache: "no-store" }), api<Project[]>("/projects"),
        api<QuotaUsage>("/auth/usage"), api<CloudJob[]>("/video/cloud/job-records"),
        api<Record<string, Provider>>("/providers"),
      ]);
      if (!sessionResponse.ok) throw new Error("Your session expired. Sign in again to continue.");
      setUser(await sessionResponse.json() as User);
      setProjects(nextProjects); setUsage(nextUsage); setJobs(nextJobs);
      setCloud(providers.video_cloud || null);
      setLoaded(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The AutoTube API is unavailable.");
    } finally { setLoading(false); }
  }

  useEffect(() => { void refresh(); }, []);

  async function logout() {
    setBusy(true); setError("");
    try {
      const response = await fetch("/api/auth/logout", { method: "POST", cache: "no-store" });
      if (!response.ok) throw new Error("Could not clear the session. Try again.");
      router.replace("/login"); router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign out.");
    } finally { setBusy(false); }
  }

  const used = usage ? usage.successful_jobs + usage.reserved_jobs : 0;
  const progress = usage ? Math.min(100, used / Math.max(1, usage.quota_limit) * 100) : 0;
  const history = [
    ...jobs.map(job => ({ id: job.id, projectId: job.project_id, status: job.status, createdAt: job.created_at, detail: job.failure_code || `Cloud job ${job.id.slice(0, 8)}`, kind: "Cloud" })),
    ...projects.flatMap(project => project.jobs.map(job => ({ id: job.id, projectId: project.id, status: job.status, createdAt: job.created_at, detail: job.error_code || job.stage, kind: "Local" }))),
  ].sort((left, right) => right.createdAt.localeCompare(left.createdAt));

  return <main className="dashboard-shell">
    <header className="studio-topbar">
      <Link className="brand brand-light" href="/"><span className="brand-mark"><Clapperboard size={17}/></span><span>auto<span className="brand-accent">tube</span><small>AI</small></span></Link>
      <nav className="studio-topnav"><Link href="/studio"><Film size={15}/> Studio</Link><Link href="/projects"><FolderOpen size={15}/> Projects</Link></nav>
      <div className="dashboard-actions"><span className="dashboard-profile">{user.email}</span><button className="outline-button" onClick={logout} disabled={busy}><LogOut size={14}/>{busy ? "Signing out…" : "Sign out"}</button></div>
    </header>
    <section className="dashboard-content">
      <div className="dashboard-heading"><div><span className="section-kicker">YOUR ACCOUNT</span><h1>Welcome back</h1><p>Your projects, account quota, and generation history.</p></div><div className="dashboard-actions"><span className="dashboard-profile">{user.email}</span><button className="outline-button" onClick={() => void refresh()} disabled={loading}><RefreshCw size={13}/>{loading ? "Refreshing…" : "Refresh"}</button></div></div>
      {error && <div className="dashboard-alert" role="alert">{error}</div>}
      <div className="dashboard-grid">
        <section className="dashboard-card" aria-labelledby="quota-title"><h2 id="quota-title">Monthly video quota</h2>
          {loading && !usage ? <p className="dashboard-loading">Loading quota…</p> : usage ? <><div className="quota-value">{usage.remaining_jobs}<small> / {usage.quota_limit} remaining</small></div><div className="quota-meter" aria-label={`${usage.remaining_jobs} of ${usage.quota_limit} generations remaining`}><span style={{ width: `${progress}%` }}/></div><p className="quota-meta">{usage.successful_jobs} successful · {usage.reserved_jobs} in progress · UTC month {usage.month_utc}</p></> : <p className="dashboard-empty">Quota details are unavailable until the backend responds.</p>}
        </section>
        <section className="dashboard-card dashboard-projects" aria-labelledby="projects-title"><h2 id="projects-title">Your projects</h2>
          {loading && projects.length === 0 ? <p className="dashboard-loading">Loading projects…</p> : projects.length ? <div className="dashboard-list">{projects.slice(0, 4).map(project => <Link className="dashboard-row" href={`/studio?project=${encodeURIComponent(project.id)}`} key={project.id}><span><b>{project.title}</b><small>{project.scenes.length} scenes · Updated {new Date(project.updated_at).toLocaleDateString()}</small></span><ArrowRight size={14}/></Link>)}</div> : loaded ? <p className="dashboard-empty">No projects yet. Start a script in the studio to create your first project.</p> : null}
          <Link className="dashboard-link" href="/projects">Open all projects <ArrowRight size={13}/></Link>
        </section>
        <section className="dashboard-card dashboard-jobs" aria-labelledby="jobs-title"><h2 id="jobs-title">Generation job history</h2>
          {loading && history.length === 0 ? <p className="dashboard-loading">Loading job history…</p> : history.length ? <div className="dashboard-list">{history.map(job => {
            const project = projects.find(row => row.id === job.projectId);
            return <div className="dashboard-row" key={`${job.kind}-${job.id}`}><span><b>{project?.title || "Project"}</b><small>{job.kind} · {new Date(job.createdAt).toLocaleString()} · {job.detail}</small></span><span className="dashboard-status">{job.status}</span></div>;
          })}</div> : loaded ? <p className="dashboard-empty">No generation jobs yet.</p> : null}
          <div className="cloud-status"><b>Cloud video generation: {cloud?.available && cloud.configured ? "available" : "unavailable"}.</b> {cloud?.message || "Provider status could not be loaded."} Generation remains subject to backend availability.</div>
        </section>
        <section className="dashboard-card"><h2>Account</h2><p className="dashboard-muted">Signed in as<br/><b>{user.email}</b></p><p className="dashboard-muted">Projects and job history come from your authenticated account.</p><Link className="dashboard-link" href="/studio"><Clapperboard size={13}/> Open studio <ArrowRight size={13}/></Link></section>
      </div>
    </section>
  </main>;
}
