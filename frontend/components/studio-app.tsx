"use client";

import Link from "next/link";
import Image from "next/image";
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, AudioLines, Check, ChevronDown, Clapperboard, Clock3, Download, FileText, Film, FolderOpen, ImagePlus, LoaderCircle, Mic2, Languages, Plus, RefreshCw, Save, Search, Settings2, Sparkles, Trash2, WandSparkles, X } from "lucide-react";
import { api, API_BASE, uploadReferenceImage, type Job, type Project, type ProjectResponse, type Provider, type ReferenceImage, type Scene } from "@/lib/api";
import { copy, studioCopy, type Language } from "@/lib/i18n";

const defaultScript = "";
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "Something went wrong. Please try again.";

export default function StudioApp({ initialView = "studio" }: { initialView?: "studio" | "projects" }) {
  const [view, setView] = useState(initialView);
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [title, setTitle] = useState("");
  const [script, setScript] = useState(defaultScript);
  const [referenceImages, setReferenceImages] = useState<ReferenceImage[]>([]);
  const [referenceImagesLoading, setReferenceImagesLoading] = useState(false);
  const [referenceSceneId, setReferenceSceneId] = useState("");
  const [language, setLanguage] = useState<Language>("en");
  const [aspect, setAspect] = useState<"16:9" | "9:16" | "1:1">("16:9");
  const [scenes, setScenes] = useState<Scene[]>([]);
  const [selectedScene, setSelectedScene] = useState<string | null>(null);
  const [editingScenes, setEditingScenes] = useState(false);
  const [providers, setProviders] = useState<Record<string, Provider>>({});
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [warning, setWarning] = useState("");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [savedLanguage, setSavedLanguage] = useState(false);
  const assetProjectId = useRef<string | null>(null);
  const assetRefreshId = useRef(0);
  const assetActionLocked = useRef(false);
  const t = copy[language]; const s = studioCopy[language];
  const words = useMemo(() => script.trim() ? script.trim().split(/\s+/u).length : 0, [script]);
  const activeJobs = new Set(["PENDING", "ANALYZING", "SCENE_GENERATION", "VIDEO_GENERATION", "AUDIO_GENERATION", "RENDERING"]);
  const hasActiveJob = !!job && activeJobs.has(job.status);

  async function refreshProjects() {
    const rows = await api<Project[]>("/projects");
    setProjects(rows);
    return rows;
  }
  useEffect(() => {
    const saved = localStorage.getItem("autotube-language");
    if (saved === "en" || saved === "te") { setLanguage(saved); document.documentElement.lang = saved; }
    api<Project[]>("/projects").then(setProjects).catch(err => setError(errorMessage(err)));
    api<Record<string, Provider>>("/providers").then(setProviders).catch(() => setProviders({}));
    const projectId = new URLSearchParams(window.location.search).get("project");
    if (projectId) api<Project>(`/projects/${projectId}`).then(selectProject).catch(err => setError(errorMessage(err)));
  }, []);
  useEffect(() => {
    if (!job || !activeJobs.has(job.status)) return;
    const timer = window.setInterval(() => api<Job>(`/jobs/${job.id}`).then(setJob).catch(err => { setError(errorMessage(err)); window.clearInterval(timer); }), 1200);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status]);
  useEffect(() => {
    if (job?.status !== "COMPLETED" || !project?.id) return;
    api<Project>(`/projects/${project.id}`).then(updated => { setProject(updated); setScenes(updated.scenes); });
  }, [job?.status, project?.id]);
  async function refreshReferenceImages(projectId: string) {
    const requestId = ++assetRefreshId.current;
    if (assetProjectId.current === projectId) setReferenceImagesLoading(true);
    try {
      const rows = await api<ReferenceImage[]>(`/projects/${projectId}/images`);
      if (assetProjectId.current === projectId && requestId === assetRefreshId.current) setReferenceImages(rows);
      return rows;
    } finally {
      if (assetProjectId.current === projectId && requestId === assetRefreshId.current) setReferenceImagesLoading(false);
    }
  }
  function selectProject(item: Project) {
    assetProjectId.current = item.id;
    setReferenceImages([]); setReferenceSceneId("");
    setProject(item); setTitle(item.title); setScript(item.script); setLanguage(item.language); setAspect(item.aspect_ratio); setScenes(item.scenes); setJob(item.jobs[0] || null); setSelectedScene(item.scenes[0]?.id || null); setWarning(""); setError(""); setMessage("");
    refreshReferenceImages(item.id).catch(err => { if (assetProjectId.current === item.id) setError(errorMessage(err)); });
  }
  function changeLanguage(value: Language) { setLanguage(value); document.documentElement.lang = value; localStorage.setItem("autotube-language", value); }
  async function addReferenceImages(files: FileList | null) {
    if (!files?.length || assetActionLocked.current) return;
    const remaining = 10 - referenceImages.length;
    if (remaining <= 0) { setError("This project already has the maximum of 10 reference images."); return; }
    assetActionLocked.current = true;
    const allFiles = Array.from(files);
    const selectedFiles = allFiles.slice(0, remaining);
    const failedFiles = allFiles.slice(remaining).map(file => ({ name: file.name, reason: "The project limit is 10 reference images." }));
    setBusy("images"); setError(""); setMessage("");
    try {
      let active = project;
      if (!active) {
        active = await api<Project>("/projects", { method: "POST", body: JSON.stringify({ title: title.trim() || "Untitled video", script, language, aspect_ratio: aspect, options: { narration: false, subtitles: false, music: false } }) });
        assetProjectId.current = active.id;
        setProject(active); setReferenceImages([]); await refreshProjects();
      }
      const uploadedFiles: string[] = [];
      for (const file of selectedFiles) {
        try {
          await uploadReferenceImage(active.id, file, referenceSceneId || undefined);
          uploadedFiles.push(file.name);
        } catch (err) {
          failedFiles.push({ name: file.name, reason: errorMessage(err) });
        }
      }
      if (assetProjectId.current === active.id) {
        setMessage(uploadedFiles.length ? `Uploaded: ${uploadedFiles.join(", ")}.` : "");
        setError(failedFiles.length ? `Could not upload ${failedFiles.length} file${failedFiles.length === 1 ? "" : "s"}: ${failedFiles.map(file => `${file.name} — ${file.reason}`).join("; ")}` : "");
      }
      try {
        await refreshReferenceImages(active.id);
      } catch (err) {
        if (assetProjectId.current === active.id) setError(current => [current, `Uploads were attempted, but the saved image list could not be refreshed: ${errorMessage(err)}`].filter(Boolean).join(" "));
      }
    } catch (err) {
      if (!selectedFiles.length && failedFiles.length) setError(failedFiles.map(file => `${file.name} — ${file.reason}`).join("; "));
      else setError(errorMessage(err));
    } finally {
      assetActionLocked.current = false;
      setBusy("");
    }
  }
  async function removeReferenceImage(item: ReferenceImage) {
    if (!project || assetActionLocked.current) return;
    const projectId = project.id;
    assetActionLocked.current = true;
    setBusy(`delete-image-${item.filename}`); setError(""); setMessage("");
    try {
      await api(`/projects/${projectId}/images/${encodeURIComponent(item.filename)}`, { method: "DELETE" });
      if (assetProjectId.current === projectId) setReferenceImages(rows => rows.filter(row => row.filename !== item.filename));
      setMessage(`Deleted ${item.name}.`);
      try { await refreshReferenceImages(projectId); }
      catch (err) { if (assetProjectId.current === projectId) setError(`The image was deleted, but its list could not be refreshed: ${errorMessage(err)}`); }
    } catch (err) { if (assetProjectId.current === projectId) setError(errorMessage(err)); }
    finally { assetActionLocked.current = false; setBusy(""); }
  }
  async function saveDraft(): Promise<Project | null> {
    setError(""); setBusy("save");
    try {
      if (!script.trim() && !project) throw new Error("Add a script before saving a project.");
      const data = { title: title.trim() || "Untitled video", script, language, aspect_ratio: aspect, options: { narration: false, subtitles: false, music: false } };
      const saved = project ? await api<Project>(`/projects/${project.id}`, { method: "PUT", body: JSON.stringify(data) }) : await api<Project>("/projects", { method: "POST", body: JSON.stringify(data) });
      selectProject(saved); await refreshProjects(); setMessage(s.savedLocal); return saved;
    } catch (err) { setError(errorMessage(err)); return null; }
    finally { setBusy(""); }
  }
  async function analyze(renderVideo = false) {
    if (script.trim().length < 20) { setError("Enter at least 20 characters of script before analyzing."); document.getElementById("script-input")?.focus(); return; }
    setError(""); setWarning(""); setMessage(""); setBusy("analyze");
    try {
      let active = project;
      const data = { title: title.trim() || "Untitled video", script, language, aspect_ratio: aspect, options: { narration: false, subtitles: false, music: false } };
      if (!active) active = await api<Project>("/projects", { method: "POST", body: JSON.stringify(data) });
      else active = await api<Project>(`/projects/${active.id}`, { method: "PUT", body: JSON.stringify(data) });
      const result = await api<ProjectResponse>(`/projects/${active.id}/analyze-script`, { method: "POST", body: JSON.stringify({ script, language, title: data.title }) });
      selectProject(result.project); setScenes(result.project.scenes); setWarning(result.warning || "");
      const outlineMessage = result.analysis_mode === "ollama" ? s.outlineAi : s.outlineLocal;
      if (renderVideo) {
        const render = await api<{ job: Job; engine_message: string }>(`/projects/${result.project.id}/generate-video`, { method: "POST" });
        setJob(render.job);
        setMessage(`${outlineMessage} ${render.job.status === "FAILED" ? render.job.error_message || render.engine_message : "Animated video generation started."}`);
      } else setMessage(outlineMessage);
      await refreshProjects();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(""); }
  }
  async function saveScene(scene: Scene) {
    if (!project) return;
    setBusy(`scene-${scene.id}`); setError(""); setMessage("");
    try {
      const result = await api<{ scene: Scene }>(`/projects/${project.id}/scenes/${scene.id}`, { method: "PATCH", body: JSON.stringify({ description: scene.description, visual_prompt: scene.visual_prompt, duration_seconds: scene.duration_seconds, camera_movement: scene.camera_movement, lighting: scene.lighting, narration: scene.narration }) });
      setScenes(rows => rows.map(row => row.id === scene.id ? { ...row, ...result.scene } : row));
      setMessage(s.sceneSaved); setEditingScenes(false);
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(""); }
  }
  async function generateVideo() {
    if (!project) { setError("Save and outline a project before requesting video generation."); return; }
    setBusy("video"); setError(""); setMessage("");
    try { const result = await api<{ job: Job; engine_message: string }>(`/projects/${project.id}/generate-video`, { method: "POST" }); setJob(result.job); setMessage(result.engine_message); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(""); }
  }
  async function retryJob() {
    if (!job) return;
    setBusy("retry"); setError("");
    try { const result = await api<{ job: Job; engine_message: string }>(`/jobs/${job.id}/retry`, { method: "POST" }); setJob(result.job); setMessage(result.engine_message); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(""); }
  }
  async function cancelJob() {
    if (!job) return;
    setBusy("cancel");
    try { setJob(await api<Job>(`/jobs/${job.id}/cancel`, { method: "POST" })); setMessage("Job cancelled."); }
    catch (err) { setError(errorMessage(err)); }
    finally { setBusy(""); }
  }
  async function deleteProject(item: Project) {
    if (assetActionLocked.current) return;
    if (!window.confirm(`Delete ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Â¦ÃƒÂ¢Ã¢â€šÂ¬Ã…â€œ${item.title}ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â and its local project data?`)) return;
    try { await api(`/projects/${item.id}`, { method: "DELETE" }); await refreshProjects(); if (project?.id === item.id) { assetProjectId.current = null; assetRefreshId.current++; setReferenceImages([]); setReferenceSceneId(""); setReferenceImagesLoading(false); setProject(null); setScenes([]); setTitle(""); setScript(""); setJob(null); } setMessage("Project deleted."); setError(""); }
    catch (err) { setError(errorMessage(err)); }
  }
  function newProject() { assetProjectId.current = null; assetRefreshId.current++; setProject(null); setTitle(""); setScript(""); setReferenceImages([]); setReferenceSceneId(""); setReferenceImagesLoading(false); setLanguage("en"); setAspect("16:9"); setScenes([]); setSelectedScene(null); setJob(null); setWarning(""); setError(""); setMessage(s.localDraft); setView("studio"); }
  function updateScene(id: string, key: keyof Scene, value: string | number) { setScenes(rows => rows.map(row => row.id === id ? { ...row, [key]: value } : row)); }
  const filteredProjects = projects.filter(item => item.title.toLowerCase().includes(query.toLowerCase()));
  const readyVideo = !!providers.video?.ready;
  const selected = scenes.find(scene => scene.id === selectedScene) || scenes[0];

  return <main className="studio-shell">
    <header className="studio-topbar"><Link href="/" className="brand brand-light"><span className="brand-mark"><Clapperboard size={17}/></span><span>auto<span className="brand-accent">tube</span><small>AI</small></span></Link><div className="studio-topnav"><Link className={view === "studio" ? "topnav-active" : ""} href="/studio"><Film size={15}/> {s.studio}</Link><Link className={view === "projects" ? "topnav-active" : ""} href="/projects"><FolderOpen size={15}/> {s.projects}</Link><Link href="/dashboard">Account</Link><Link href="/settings"><Settings2 size={15}/> {s.settings}</Link></div><div className="topbar-right"><span className={`top-engine ${readyVideo ? "engine-ready" : ""}`}><i/>{readyVideo ? "LOCAL VIDEO READY" : s.activeLocal}</span><label className="language-switch dark-language"><Languages size={15}/><select aria-label={t.language} value={language} onChange={event => changeLanguage(event.target.value as Language)}><option value="en">EN</option><option value="te">{s.teluguLanguage}</option></select></label></div></header>
    <div className="studio-grid"><aside className="project-rail"><div className="rail-heading"><div><span className="section-kicker">WORKSPACE</span><h2>{view === "projects" ? "Your projects" : s.projects}</h2></div><button className="icon-button" aria-label="New project" onClick={newProject}><Plus size={17}/></button></div><label className="project-search"><Search size={15}/><input value={query} onChange={event => setQuery(event.target.value)} placeholder={s.searchProjects}/></label><button className="new-project-button" onClick={newProject}><Plus size={15}/> {s.newProject}</button><div className="project-list">{filteredProjects.map(item => <div className={`project-item ${project?.id === item.id ? "project-item-active" : ""}`} key={item.id}><button onClick={() => { selectProject(item); setView("studio"); }}><span className="project-thumb"><Clapperboard size={16}/></span><span><b>{item.title}</b><small>{item.scenes.length ? `${item.scenes.length} scenes` : "Draft"} ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· {new Date(item.updated_at).toLocaleDateString()}</small></span></button><button className="project-delete" aria-label={`Delete ${item.title}`} onClick={() => deleteProject(item)}><Trash2 size={13}/></button></div>)}{!filteredProjects.length && <p className="empty-projects">{projects.length ? s.noMatching : s.noProjects}</p>}</div><div className="rail-engine"><span className="section-kicker">CONNECTED TOOLS</span><div><i className={providers.ai?.connected ? "status-dot status-on" : "status-dot status-muted"}/><span>Ollama</span><small>{providers.ai?.connected ? "READY" : "SETUP"}</small></div><div><i className={readyVideo ? "status-dot status-on" : "status-dot status-muted"}/><span>Video engine</span><small>{readyVideo ? "READY" : "SETUP"}</small></div><Link href="/settings">View setup details <ArrowRight size={13}/></Link></div></aside>
      <section className="editor-pane"><div className="editor-titlebar"><div><span className="section-kicker">{view === "projects" ? "PROJECT LIBRARY" : "SCRIPT TO CINEMA"}</span><h1>{view === "projects" ? s.projectHistory : s.createFilm}</h1></div><div className="editor-title-actions"><button className="subtle-button" onClick={() => { setView("projects"); refreshProjects().catch(err => setError(errorMessage(err))); }}><FolderOpen size={14}/> {s.history}</button><button className="subtle-button" disabled={busy !== ""} onClick={() => { void saveDraft(); }}><Save size={14}/> Save draft</button></div></div>
        {view === "projects" ? <div className="history-panel"><p>Projects are stored in the local SQLite database on this computer.</p>{filteredProjects.map(item => <button className="history-row" key={item.id} onClick={() => { selectProject(item); setView("studio"); }}><span><b>{item.title}</b><small>{item.scenes.length} scenes ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· {item.language === "te" ? "Telugu" : "English"}</small></span><span className="history-state">{item.jobs[0]?.status || (item.scenes.length ? "SCENES READY" : "DRAFT")}</span><ArrowRight size={15}/></button>)}</div> : <>
        <div className="editor-panels"><section className="script-panel"><div className="panel-heading"><div><FileText size={16}/><h2>{s.script}</h2></div><button className="select-chip" onClick={() => setSavedLanguage(!savedLanguage)} aria-expanded={savedLanguage}>{s.aiOutline} <ChevronDown size={13}/></button></div>{savedLanguage && <div className="outline-note">{s.outlineHint}</div>}<label className="field-label" htmlFor="project-title">{s.videoTitle}</label><input id="project-title" className="title-input" value={title} onChange={event => setTitle(event.target.value)} placeholder={s.titlePlaceholder} maxLength={160}/><div className="field-row"><label className="field-label" htmlFor="script-language">{s.language}</label><label className="field-label" htmlFor="aspect-ratio">{s.aspect}</label></div><div className="field-row"><select id="script-language" className="field-select" value={language} onChange={event => changeLanguage(event.target.value as Language)}><option value="en">English</option><option value="te">{s.teluguLanguage}</option></select><select id="aspect-ratio" className="field-select" value={aspect} onChange={event => setAspect(event.target.value as typeof aspect)}><option value="16:9">16:9 - YouTube</option><option value="9:16">9:16 - Shorts</option><option value="1:1">1:1 - Square</option></select></div><label className="field-label script-label" htmlFor="script-input">{s.yourScript}</label><textarea id="script-input" className="script-input" value={script} onChange={event => { setScript(event.target.value); if (error) setError(""); }} placeholder="Paste your script here..." maxLength={20000}/><div className="reference-uploader"><div className="reference-upload-row"><label className="reference-pick"><ImagePlus size={14}/><span>Add reference images</span><input type="file" accept="image/jpeg,image/png,image/webp" multiple disabled={busy !== ""} onChange={event => { void addReferenceImages(event.target.files); event.target.value = ""; }}/></label><small>Attach up to 10 JPEG, PNG, or WebP images (12 MB each).</small></div><label className="field-label" htmlFor="reference-scene">Associate image with a scene (optional)</label><select id="reference-scene" className="field-select" aria-label="Reference image scene association" value={referenceSceneId} disabled={busy !== ""} onChange={event => setReferenceSceneId(event.target.value)}><option value="">Project-level reference</option>{scenes.map(scene => <option key={scene.id} value={scene.id}>Scene {scene.number}: {scene.description}</option>)}</select><small>Scene association is saved for organization; video reference selection remains project-wide.</small>{referenceImagesLoading && <p role="status">Loading saved reference images...</p>}{referenceImages.length > 0 && <div className="reference-image-list">{referenceImages.map(image => <div className="reference-image" key={image.filename}><Image src={`${API_BASE}${image.url}`} alt={image.name} width={56} height={44} unoptimized/><span title={image.name}>{image.name}</span>{image.scene_id && <small>Scene {scenes.find(scene => scene.id === image.scene_id)?.number ?? "linked"}</small>}<button type="button" aria-label={`Remove ${image.name}`} disabled={busy !== ""} onClick={() => void removeReferenceImage(image)}><X size={12}/></button></div>)}</div>}</div><div className="script-count"><span>{words} words</span><span>{script.length.toLocaleString()} / 20,000 characters</span></div>{script.trim().length < 20 && <small className="script-requirement">Enter at least 20 characters to analyze your script.</small>}<div className="script-actions"><button className="outline-button" disabled={busy !== ""} onClick={() => { void analyze(); }}><Sparkles size={15}/>{busy === "analyze" ? "Analyzing..." : "Analyze script"}</button><button className="button-gradient" disabled={busy !== ""} onClick={() => analyze(true)}><WandSparkles size={15}/>{busy === "analyze" ? "Preparing video..." : "Generate animated video"}<ArrowRight size={15}/></button></div><div className="field-label settings-label">{s.videoSettings}</div><label className="setting-row"><span><Clock3 size={15}/> Target duration</span><select disabled={!readyVideo} defaultValue=""><option value="">{s.noVideoEngine}</option></select></label><label className="setting-row setting-disabled"><span><Mic2 size={15}/> Narration</span><small>Unavailable ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· no TTS voice configured</small></label><label className="setting-row setting-disabled"><span><AudioLines size={15}/> Subtitles &amp; music</span><small>Unavailable ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· audio tools not configured</small></label></section>
          <section className="scene-panel"><div className="panel-heading"><div><Clapperboard size={16}/><h2>{s.sceneBoard}</h2><span className="scene-number-badge">{scenes.length}</span></div>{scenes.length > 0 && <button className="text-action" onClick={() => setEditingScenes(!editingScenes)}>{editingScenes ? <><X size={14}/> {s.done}</> : <><Settings2 size={14}/> Edit scenes</>}</button>}</div><div className="scene-board-meta"><span>{project ? project.title : s.unsavedStory}</span><span>{aspect} <i/> {language === "te" ? "TELUGU" : "ENGLISH"}</span></div>{!scenes.length ? <div className="empty-scene-state"><div className="empty-scene-icon"><Film size={24}/></div><h3>{s.emptyScenes}</h3><p>{s.emptyScenesBody}</p><span><i/> NO GENERATED FOOTAGE</span></div> : <div className="scene-list">{scenes.map(scene => <article className={`scene-card ${selectedScene === scene.id ? "scene-card-selected" : ""}`} key={scene.id} onClick={() => setSelectedScene(scene.id)}><div className="scene-card-head"><span className="scene-index">{String(scene.number).padStart(2, "0")}</span><span className="scene-duration">{scene.duration_seconds}s</span><span className="scene-status">OUTLINE</span></div>{editingScenes ? <><label className="sr-only" htmlFor={`description-${scene.id}`}>Scene description</label><textarea id={`description-${scene.id}`} className="scene-edit-input" value={scene.description} onChange={event => updateScene(scene.id, "description", event.target.value)}/><label className="sr-only" htmlFor={`prompt-${scene.id}`}>Visual prompt</label><textarea id={`prompt-${scene.id}`} className="scene-edit-input prompt-edit" value={scene.visual_prompt} onChange={event => updateScene(scene.id, "visual_prompt", event.target.value)}/><label className="sr-only" htmlFor={`narration-${scene.id}`}>Scene narration</label><textarea id={`narration-${scene.id}`} className="scene-edit-input" value={scene.narration} onChange={event => updateScene(scene.id, "narration", event.target.value)}/><button className="scene-save" disabled={busy === `scene-${scene.id}`} onClick={event => { event.stopPropagation(); saveScene(scene); }}>{busy === `scene-${scene.id}` ? <LoaderCircle size={13} className="spin"/> : <Save size={13}/>} Save scene</button></> : <><h3>{scene.description}</h3><p>{scene.visual_prompt}</p><div className="scene-card-footer"><span>{scene.camera_movement || "Camera movement not specified"}</span><span>{scene.clip_available ? "CLIP READY" : "NO CLIP"}</span></div></>}</article>)}</div>}
          <div className="preview-stage"><div className="preview-stage-top"><span><span className="status-dot status-muted"/>{s.preview}</span><span>{project?.jobs[0]?.status || s.noRender}</span></div>{job?.video_available && project ? <video controls src={`${API_BASE}/projects/${project.id}/video`} className="real-video"/> : <div className="preview-empty"><div className="preview-orbit"><Film size={24}/></div><b>{job?.status === "FAILED" ? s.noVideo : s.previewAfter}</b><span>{s.noSubstitute}</span></div>}</div></section></div>
        <section className="output-panel"><div className="output-copy"><div className="output-icon"><Film size={16}/></div><div><b>{s.generateMoving}</b><p>{providers.video?.message || "Check engine setup before rendering. No output is simulated."}</p>{providers.video_cloud && <p className="cloud-unavailable">Cloud video generation: {providers.video_cloud.available ? "available" : "unavailable"}. {providers.video_cloud.message}</p>}</div></div><div className="output-actions">{hasActiveJob && <button className="subtle-button" disabled={busy !== ""} onClick={cancelJob}><X size={14}/> {s.cancelJob}</button>}{job?.status === "FAILED" && <button className="outline-button retry-button" disabled={busy !== ""} onClick={retryJob}><RefreshCw size={14}/> {busy === "retry" ? "RetryingÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¦" : "Retry failed job"}</button>}<button className="button-gradient" disabled={!project || scenes.length === 0 || busy !== "" || hasActiveJob} onClick={generateVideo}><Film size={15}/>{busy === "video" ? "StartingÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡Ãƒâ€šÃ‚Â¬ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¦" : "Generate video"}<ArrowRight size={15}/></button></div></section>
        <section className="job-status-panel" aria-live="polite"><div className="job-status-heading"><span className={`status-dot ${job?.status === "COMPLETED" ? "status-on" : job?.status === "FAILED" ? "status-error" : "status-muted"}`}/><b>{job ? `${job.status.replaceAll("_", " ")} ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· ${job.stage}` : s.noJobs}</b>{job && <small>JOB {job.id.slice(0, 8).toUpperCase()}</small>}</div>{job?.error_message && <p className="job-error">{job.error_message}</p>}{job?.video_available && project && <a className="outline-button" href={`${API_BASE}/projects/${project.id}/download`}><Download size={14}/> Download MP4</a>}</section>
        </>}
        {warning && <div className="notice notice-warning"><span>LOCAL OUTLINE</span>{warning}</div>}{message && <div className="notice notice-success"><Check size={15}/>{message}</div>}{error && <div className="notice notice-error" role="alert"><X size={15}/>{error}</div>}
      </section>
      <aside className="inspector-panel"><div className="inspector-title"><div><span className="section-kicker">INSPECTOR</span><h2>{selected ? `Scene ${String(selected.number).padStart(2, "0")}` : "Project details"}</h2></div><Sparkles size={17}/></div>{selected ? <><div className="inspector-visual"><div className="inspector-sun"/><div className="inspector-hills"/><span>SCENE OUTLINE</span></div><div className="inspector-section"><span>DESCRIPTION</span><p>{selected.description}</p></div><div className="inspector-section"><span>VISUAL PROMPT</span><p>{selected.visual_prompt}</p></div><div className="inspector-section"><span>CAMERA ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· LIGHT</span><p>{selected.camera_movement || "Not specified"} ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· {selected.lighting || "Not specified"}</p></div></> : <div className="inspector-empty"><Clapperboard size={21}/><p>Select a scene to review its prompt and details.</p></div>}<div className="inspector-bottom"><span>PROJECT STATUS</span><strong>{project ? (scenes.length ? "SCENES READY" : "DRAFT") : "NO PROJECT SELECTED"}</strong><p>Scenes are saved locally. Video generation requires a configured ComfyUI workflow and FFmpeg.</p><Link href="/settings">Engine settings <ArrowRight size={13}/></Link></div></aside>
    </div>
    <footer className="studio-footer"><span>AutoTube AI ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· Local workspace</span><span><i className="status-dot status-on"/> API {error.includes("Start the backend") ? "UNAVAILABLE" : "CONNECTED OR CHECKING"}</span><span>NO FAKE PROGRESS ÃƒÆ’Ã†â€™ÃƒÂ¢Ã¢â€šÂ¬Ã…Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· NO FAKE VIDEO</span></footer>
  </main>;
}
