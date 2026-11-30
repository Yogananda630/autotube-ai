"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, useState } from "react";
import { ArrowLeft, ArrowRight, Clapperboard, LoaderCircle } from "lucide-react";
import type { User } from "@/lib/api";

type Mode = "login" | "register";

function messageFrom(payload: { detail?: unknown } | null, fallback: string): string {
  const detail = payload?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: unknown } | undefined;
    if (typeof first?.msg === "string") return first.msg;
  }
  if (detail && typeof detail === "object" && "message" in detail && typeof detail.message === "string") return detail.message;
  return fallback;
}

export default function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter();
  const search = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const registering = mode === "register";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(""); setSuccess("");
    const normalizedEmail = email.trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(normalizedEmail)) { setError("Enter a valid email address."); return; }
    if (!password) { setError("Enter your password."); return; }
    if (registering) {
      if (password.length < 12 || password.length > 128 || !/[A-Za-z]/.test(password) || !/[0-9]/.test(password)) {
        setError("Use 12–128 characters with at least one letter and one number."); return;
      }
      if (password !== confirmation) { setError("Your passwords do not match."); return; }
    }
    setBusy(true);
    try {
      const response = await fetch(`/api/auth/${mode}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: normalizedEmail, password }), cache: "no-store",
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) throw new Error(messageFrom(payload, registering ? "Could not create your account." : "Email or password is incorrect."));
      if (registering) {
        setSuccess("Your account is ready. Sign in to open your workspace.");
        setPassword(""); setConfirmation("");
      } else {
        const user = payload?.user as User | undefined;
        if (!user?.id || !user.email) throw new Error("The authentication service returned an invalid session.");
        const next = search.get("next");
        const destination = next?.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
        router.replace(destination);
        router.refresh();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "The authentication service is unavailable.");
    } finally { setBusy(false); }
  }

  return <main className="auth-shell">
    <header className="auth-top"><Link className="brand brand-light" href="/"><span className="brand-mark"><Clapperboard size={17}/></span><span>auto<span className="brand-accent">tube</span><small>AI</small></span></Link><Link href="/" className="auth-back"><ArrowLeft size={14}/> Home</Link></header>
    <section className="auth-card" aria-labelledby="auth-title">
      <span className="section-kicker">YOUR CREATIVE WORKSPACE</span>
      <h1 id="auth-title">{registering ? "Create your account" : "Welcome back"}</h1>
      <p className="auth-intro">{registering ? "Save your projects and scenes to your personal workspace." : "Sign in to continue to your AutoTube AI workspace."}</p>
      {success && <div className="auth-success" role="status">{success}</div>}
      {error && <div className="auth-error" role="alert">{error}</div>}
      <form onSubmit={submit} noValidate>
        <label htmlFor="auth-email">Email</label>
        <input id="auth-email" type="email" autoComplete="email" inputMode="email" maxLength={254} required value={email} onChange={event => setEmail(event.target.value)} />
        <label htmlFor="auth-password">Password</label>
        <input id="auth-password" type="password" autoComplete={registering ? "new-password" : "current-password"} maxLength={128} required value={password} onChange={event => setPassword(event.target.value)} />
        {registering && <>
          <small className="auth-hint">At least 12 characters, with a letter and a number.</small>
          <label htmlFor="auth-confirm">Confirm password</label>
          <input id="auth-confirm" type="password" autoComplete="new-password" maxLength={128} required value={confirmation} onChange={event => setConfirmation(event.target.value)} />
        </>}
        <button className="button-blue auth-submit" type="submit" disabled={busy}>{busy ? <><LoaderCircle className="spin" size={15}/> {registering ? "Creating account…" : "Signing in…"}</> : <>{registering ? "Create account" : "Sign in"}<ArrowRight size={15}/></>}</button>
      </form>
      <p className="auth-switch">{registering ? "Already have an account?" : "New to AutoTube AI?"} <Link href={registering ? "/login" : "/register"}>{registering ? "Sign in" : "Create an account"}</Link></p>
    </section>
    <p className="auth-footnote">Your password is sent only to the AutoTube backend over this session and is never stored by the browser.</p>
  </main>;
}
