import { redirect } from "next/navigation";
import DashboardApp from "@/components/dashboard-app";
import { getCurrentUser } from "@/lib/session";

export default async function DashboardPage() {
  const user = await getCurrentUser();
  if (!user) redirect("/login?next=%2Fdashboard");
  return <DashboardApp initialUser={user}/>;
}
