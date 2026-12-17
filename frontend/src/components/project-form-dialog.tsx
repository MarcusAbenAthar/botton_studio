"use client";

import { useState, type FormEvent } from "react";
import { createProject } from "@/lib/api";
import type { Project, ProjectFormat } from "@/types/api";

type Props = { onClose: () => void; onCreated: (project: Project) => void };

export function ProjectFormDialog({ onClose, onCreated }: Props) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [format, setFormat] = useState<ProjectFormat>("button_44mm");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const project = await createProject({ name, description: description || undefined, default_format: format });
      onCreated(project);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível criar o projeto.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="fixed inset-0 z-[60] grid place-items-center bg-ink/30 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="project-dialog-title" className="w-full max-w-lg rounded-2xl border border-line bg-white p-6 shadow-xl">
      <div className="flex items-start justify-between"><div><h2 id="project-dialog-title" className="text-lg font-semibold tracking-tight text-ink">Criar projeto</h2><p className="mt-1 text-sm text-slate-500">Organize artes e escolha o formato padrão.</p></div><button type="button" onClick={onClose} aria-label="Fechar" className="rounded-md px-2 py-1 text-slate-400 hover:bg-slate-50">×</button></div>
      <form onSubmit={submit} className="mt-5 space-y-4">
        <label className="block text-xs font-medium text-slate-600">Nome do projeto<input autoFocus required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} placeholder="Ex.: Coleção de verão" className="mt-1.5 w-full rounded-lg border border-line px-3 py-2.5 text-sm text-ink outline-none focus:border-accent"/></label>
        <label className="block text-xs font-medium text-slate-600">Descrição <span className="font-normal text-slate-400">(opcional)</span><textarea maxLength={1000} rows={3} value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Uma nota sobre este projeto" className="mt-1.5 w-full resize-y rounded-lg border border-line px-3 py-2.5 text-sm text-ink outline-none focus:border-accent"/></label>
        <label className="block text-xs font-medium text-slate-600">Formato padrão<select value={format} onChange={(event) => setFormat(event.target.value as ProjectFormat)} className="mt-1.5 w-full rounded-lg border border-line bg-white px-3 py-2.5 text-sm text-ink outline-none focus:border-accent"><option value="button_44mm">Botton circular · 44 mm</option><option value="square_50mm">Quadrado · 5 × 5 cm</option></select></label>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
        <div className="flex justify-end gap-2 pt-1"><button type="button" onClick={onClose} className="rounded-lg border border-line px-4 py-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50">Cancelar</button><button disabled={busy || !name.trim()} className="rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:cursor-not-allowed disabled:opacity-50">{busy ? "Criando…" : "Criar projeto"}</button></div>
      </form>
    </section>
  </div>;
}
