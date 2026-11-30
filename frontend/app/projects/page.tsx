import StudioApp from "@/components/studio-app";
import { requireUser } from "@/lib/session";
export default async function ProjectsPage() { await requireUser("/projects"); return <StudioApp initialView="projects" />; }
