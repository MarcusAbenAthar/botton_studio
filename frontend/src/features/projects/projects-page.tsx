"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/icon";
import { ProjectFormDialog } from "@/components/project-form-dialog";
import { ProjectCard } from "@/features/projects/project-card";
import { listProjects, removeAllProjects, removeProject } from "@/lib/api";
import type { Project } from "@/types/api";

export function ProjectsPage() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [deletingAllProjects, setDeletingAllProjects] = useState(false);

  async function refresh() {
    setError("");
    try { setProjects(await listProjects()); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível carregar os projetos."); }
    finally { setLoading(false); }
  }

  useEffect(() => { void refresh(); }, []);

  async function deleteProject(project: Project) {
    if (!window.confirm(`Excluir o projeto “${project.name}”? As artes continuarão na biblioteca.`)) return;
    try { await removeProject(project.id); setProjects((items) => items.filter((item) => item.id !== project.id)); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível excluir o projeto."); }
  }

  async function deleteAllProjects() {
    if (!projects.length || !window.confirm(`Excluir TODOS os ${projects.length} ${projects.length === 1 ? "projeto" : "projetos"}? As artes continuarão na biblioteca.`)) return;
    setDeletingAllProjects(true); setError("");
    try { await removeAllProjects(); setProjects([]); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível excluir todos os projetos."); }
    finally { setDeletingAllProjects(false); }
  }

  return <main className="mx-auto max-w-[1240px] px-5 pb-12 pt-7 sm:px-8 lg:px-10 lg:pt-9">
    <header className="flex flex-col gap-5 border-b border-line pb-6 sm:flex-row sm:items-end sm:justify-between"><div><p className="text-xs font-medium text-slate-400">Espaço de trabalho / Projetos</p><h1 className="mt-2 text-[28px] font-semibold tracking-[-0.04em] text-ink">Projetos</h1><p className="mt-1.5 text-sm text-slate-500">Organize suas artes por trabalho e formato.</p></div><div className="flex items-center gap-2"><button type="button" onClick={() => setCreateOpen(true)} className="inline-flex w-fit items-center gap-2 rounded-lg bg-ink px-4 py-2.5 text-[13px] font-medium text-white hover:bg-[#293a35]"><Icon name="plus" className="h-4 w-4"/>Criar projeto</button><button type="button" disabled={!projects.length || deletingAllProjects} onClick={() => void deleteAllProjects()} className="inline-flex w-fit items-center gap-2 rounded-lg bg-rose-900/90 px-4 py-2.5 text-[13px] font-medium text-white hover:bg-rose-800 disabled:opacity-40"><Icon name="trash-2" className="h-4 w-4"/>Apagar todos ({projects.length})</button></div></header>
    {error && <p role="alert" className="mt-5 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}
    {loading ? <p className="mt-8 animate-pulse text-sm text-slate-400">Carregando projetos…</p> : projects.length ? <section className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{projects.map((project) => <ProjectCard key={project.id} project={project} onDelete={deleteProject}/>)}</section> : <section className="mt-6 rounded-xl border border-dashed border-[#cfd8d2] bg-white px-6 py-16 text-center"><div className="mx-auto grid h-12 w-12 place-items-center rounded-xl bg-[#f3f6f3] text-slate-400"><Icon name="folder" className="h-5 w-5"/></div><h2 className="mt-4 text-sm font-semibold text-ink">Nenhum projeto por aqui ainda</h2><p className="mt-1.5 text-sm text-slate-500">Crie um projeto para começar a organizar suas artes.</p><button type="button" onClick={() => setCreateOpen(true)} className="mt-5 rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35]">Criar projeto</button></section>}
    {createOpen && <ProjectFormDialog onClose={() => setCreateOpen(false)} onCreated={(project) => { setProjects((items) => [project, ...items]); setCreateOpen(false); }}/>} 
  </main>;
}
