"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Brand } from "@/components/brand";
import { Icon } from "@/components/icon";

const links = [
  { label: "Visão geral", href: "/", icon: "grid" as const },
  { label: "Projetos", href: "/projects", icon: "folder" as const },
  { label: "Biblioteca de artes", href: "/library", icon: "image" as const },
  { label: "Formatos", href: "/formats", icon: "settings" as const },
];

export function Sidebar() {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  return <>
    <div className="sticky top-0 z-30 flex items-center gap-3 border-b border-line bg-white px-4 py-3 lg:hidden">
      <button type="button" className="rounded-lg border border-line bg-white p-2 text-ink hover:bg-slate-50" aria-label="Abrir navegação" onClick={() => setOpen(!open)}><Icon name="menu" className="h-5 w-5"/></button>
      <Brand />
    </div>
    {open && <button type="button" aria-label="Fechar navegação" className="fixed inset-0 z-30 bg-ink/20 lg:hidden" onClick={() => setOpen(false)} />}
    <aside className={`fixed inset-y-0 left-0 z-40 flex w-[248px] flex-col border-r border-line bg-white px-5 py-6 transition-transform lg:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}>
      <div className="px-1"><Brand /></div>
      <div className="mt-10 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">Espaço de trabalho</div>
      <nav aria-label="Navegação principal" className="mt-3 space-y-1">
        {links.map((link) => {
          const active = link.href === "/" ? pathname === "/" : pathname.startsWith(link.href);
          return <Link key={link.href} href={link.href} onClick={() => setOpen(false)} className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] font-medium transition-colors ${active ? "bg-[#eef4f1] text-accent" : "text-slate-500 hover:bg-slate-50 hover:text-ink"}`}><Icon name={link.icon} className="h-[17px] w-[17px]"/>{link.label}</Link>;
        })}
      </nav>
      <div className="mt-auto border-t border-line pt-4"><div className="flex items-center gap-3 px-2"><div className="grid h-8 w-8 place-items-center rounded-full bg-[#e8eee9] text-[11px] font-semibold text-accent">BS</div><div><p className="text-xs font-semibold text-ink">Seu espaço</p><p className="mt-0.5 text-[11px] text-slate-400">Armazenamento local</p></div></div></div>
    </aside>
  </>;
}
