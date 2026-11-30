import StudioApp from "@/components/studio-app";
import { requireUser } from "@/lib/session";
export default async function StudioPage() { await requireUser("/studio"); return <StudioApp />; }
