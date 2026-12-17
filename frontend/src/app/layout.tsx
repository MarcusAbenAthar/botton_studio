import type { Metadata } from "next";
import { Sidebar } from "@/components/sidebar";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Botton Studio — Visão geral", template: "Botton Studio — %s" },
  description: "Seu espaço para preparar materiais para bottons personalizados.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="pt-BR"><body suppressHydrationWarning><div className="min-h-screen"><Sidebar/><div className="min-h-screen lg:pl-[248px]">{children}</div></div></body></html>;
}
