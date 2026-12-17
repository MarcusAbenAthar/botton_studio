"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon } from "@/components/icon";
import { ProjectFormDialog } from "@/components/project-form-dialog";
import { ApiStatus } from "@/features/dashboard/api-status";
import { EmptyProjects } from "@/features/dashboard/empty-projects";
import { ProjectCard } from "@/features/projects/project-card";
import { listArts, listProjects } from "@/lib/api";
import type { Art, Project } from "@/types/api";

const products = [
  { name: "Botton circular", size: "44 mm", icon: "circle" as const },
  { name: "Quadrado", size: "5 × 5 cm", icon: "square" as const },
];

export function Dashboard() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectCount, setProjectCount] = useState<number | null>(null);
  const [artCount, setArtCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => {
    Promise.all([listProjects(), listArts()]).then(([projectList, arts]: [Project[], Art[]]) => {
      setProjectCount(projectList.length);
      setProjects(projectList.slice(0, 3));
      setArtCount(arts.length);
    }).catch((reason: unknown) => {
      setError(reason instanceof Error ? reason.message : "Não foi possível carregar os dados.");
    }).finally(() => setLoading(false));
  }, []);

  return <main className="mx-auto max-w-[1240px] px-5 pb-12 pt-7 sm:px-8 lg:px-10 lg:pt-9">
    <header className="flex flex-col gap-5 border-b border-line pb-6 sm:flex-row sm:items-end sm:justify-between"><div><p className="text-xs font-medium text-slate-400">Espaço de trabalho / Visão geral</p><h1 className="mt-2 text-[26px] font-semibold tracking-[-0.04em] text-ink sm:text-[30px]">Visão geral</h1><p className="mt-1.5 text-sm text-slate-500">Um espaço para transformar ideias em produtos.</p></div><button type="button" onClick={() => setCreateOpen(true)} className="inline-flex w-fit items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-[13px] font-medium text-white transition hover:bg-[#293a35]"><Icon name="plus" className="h-4 w-4"/>Criar projeto</button></header>
    {error && <p role="alert" className="mt-5 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
    <section aria-label="Indicadores" className="mt-6 grid gap-3 sm:grid-cols-2"><Metric label="Projetos" count={loading ? null : projectCount}/><Metric label="Artes na biblioteca" count={artCount}/></section>
    <div className="mt-8 grid gap-6 xl:grid-cols-[minmax(0,1.65fr)_minmax(280px,0.85fr)]"><section>{loading ? <LoadingPanel title="Projetos recentes"/> : projects.length ? <div><div className="mb-3 flex items-center justify-between"><div><h2 className="text-sm font-semibold text-ink">Projetos recentes</h2><p className="mt-1 text-xs text-slate-400">Acesse seus trabalhos recentes</p></div><Link href="/projects" className="text-xs font-medium text-accent hover:underline">Ver projetos</Link></div><div className="grid gap-3">{projects.map((project) => <ProjectCard key={project.id} project={project}/>)}</div></div> : <EmptyProjects onCreate={() => setCreateOpen(true)}/>}</section>
      <section className="rounded-xl border border-line bg-white"><div className="border-b border-line px-5 py-4 sm:px-6"><h2 className="text-sm font-semibold text-ink">Produtos</h2><p className="mt-1 text-xs text-slate-400">Formatos preparados para seus projetos</p></div><div className="divide-y divide-line">{products.map((product) => <div key={product.name} className="flex items-center gap-3.5 px-5 py-4 sm:px-6"><div className="grid h-10 w-10 place-items-center rounded-lg bg-[#f3f6f3] text-accent"><Icon name={product.icon} className="h-[18px] w-[18px]"/></div><div><p className="text-[13px] font-medium text-ink">{product.name}</p><p className="mt-1 text-xs text-slate-400">{product.size}</p></div></div>)}</div><div className="px-5 py-4 sm:px-6"><p className="text-[11px] leading-5 text-slate-400">Configure formatos, ajuste o enquadramento e exporte cartelas e mockups em cada projeto.</p></div></section></div>
    <footer className="mt-8 flex flex-col gap-2 border-t border-line pt-5 sm:flex-row sm:items-center sm:justify-between"><p className="text-[11px] text-slate-400">Botton Studio <span aria-hidden="true">·</span> Preparação de materiais para impressão</p><ApiStatus/></footer>
    {createOpen && <ProjectFormDialog onClose={() => setCreateOpen(false)} onCreated={(project) => { setProjects((current) => [project, ...current].slice(0, 3)); setProjectCount((count) => (count ?? 0) + 1); setCreateOpen(false); }}/>} 
  </main>;
}

function Metric({ label, count }: { label: string; count: number | null }) {
  return <div className="rounded-xl border border-line bg-white px-5 py-4"><p className="text-xs font-medium text-slate-500">{label}</p><div className="mt-3 flex items-baseline gap-2"><span className="text-[26px] font-semibold tracking-[-0.04em] text-ink">{count ?? "—"}</span>{count === 0 && <span className="text-[11px] text-slate-400">Nenhum item ainda</span>}</div></div>;
}

function LoadingPanel({ title }: { title: string }) {
  return <div className="rounded-xl border border-line bg-white p-6"><p className="text-sm font-semibold text-ink">{title}</p><p className="mt-3 animate-pulse text-xs text-slate-400">Carregando seus projetos…</p></div>;
}
