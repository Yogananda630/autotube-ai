import type { Metadata } from "next";
import "./globals.css";
import "./styles/auth.css";
import "./styles/reference-ui.css";
export const metadata: Metadata = { title: "AutoTube AI — Stories into cinema", description: "Turn your script into a cinematic video with open, self-hosted AI tools." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body>{children}</body></html>; }
