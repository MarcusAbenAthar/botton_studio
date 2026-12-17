import Link from "next/link";
import { Icon } from "@/components/icon";
import type { Project } from "@/types/api";

export function ProjectCard({ project, onDelete }: { project: Project; onDelete?: (project: Project) => void }) {
  const format = project.default_format === "button_44mm" ? "Botton circular · 44 mm" : "Quadrado · 5 × 5 cm";
  return <article className="group rounded-xl border border-line bg-white p-5 transition hover:border-[#cfd8d2]">
    <div className="flex items-start justify-between gap-3"><Link href={`/projects/${project.id}`} className="min-w-0 flex-1"><div className="grid h-10 w-10 place-items-center rounded-lg bg-[#f3f6f3] text-accent"><Icon name="folder" className="h-[18px] w-[18px]"/></div><h2 className="mt-4 truncate text-sm font-semibold text-ink group-hover:text-accent">{project.name}</h2><p className="mt-1 line-clamp-2 min-h-9 text-xs leading-5 text-slate-500">{project.description || "Sem descrição"}</p></Link>{onDelete && <button type="button" onClick={() => onDelete(project)} aria-label={`Excluir ${project.name}`} className="rounded-md p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"><span aria-hidden="true">×</span></button>}</div>
    <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-[11px] text-slate-400"><span>{format}</span><span>{new Date(project.updated_at).toLocaleDateString("pt-BR")}</span></div>
  </article>;
}
