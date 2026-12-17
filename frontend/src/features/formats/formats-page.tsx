"use client";

import { useEffect, useState, type FormEvent } from "react";
import { createFormat, listFormats, removeFormat, updateFormat } from "@/lib/api";
import type { FormatInput, FormatShape, PreparationFormat } from "@/types/api";

type FormValues = { name: string; shape: FormatShape; width_mm: string; height_mm: string; bleed_mm: string; safe_margin_mm: string; dpi: string };
const emptyForm: FormValues = { name: "", shape: "circular", width_mm: "44", height_mm: "44", bleed_mm: "5", safe_margin_mm: "3", dpi: "300" };

export function FormatsPage() {
  const [formats, setFormats] = useState<PreparationFormat[]>([]);
  const [loading, setLoading] = useState(true);
  const [editor, setEditor] = useState<PreparationFormat | "new" | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function refresh() {
    setError("");
    try { setFormats(await listFormats()); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível carregar os formatos."); }
    finally { setLoading(false); }
  }

  useEffect(() => { void refresh(); }, []);

  async function deleteFormat(format: PreparationFormat) {
    if (!window.confirm(`Excluir o formato “${format.name}”? Preparações existentes manterão suas medidas.`)) return;
    setError(""); setNotice("");
    try { await removeFormat(format.id); setFormats((items) => items.filter((item) => item.id !== format.id)); setNotice("Formato removido."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível excluir o formato."); }
  }

  function saveFormat(input: FormatInput, formatId?: string) {
    const action = formatId ? updateFormat(formatId, input) : createFormat(input);
    return action.then((saved) => {
      setFormats((items) => formatId ? items.map((item) => item.id === formatId ? saved : item) : [...items, saved]);
      setEditor(null);
      setNotice(formatId ? "Formato atualizado." : "Formato criado.");
      setError("");
    }).catch((reason: unknown) => {
      const message = reason instanceof Error ? reason.message : "Não foi possível salvar o formato.";
      setError(message);
      throw new Error(message);
    });
  }

  return <main className="mx-auto max-w-[1240px] px-5 pb-12 pt-7 sm:px-8 lg:px-10 lg:pt-9">
    <header className="flex flex-col gap-5 border-b border-line pb-6 sm:flex-row sm:items-end sm:justify-between"><div><p className="text-xs font-medium text-slate-400">Espaço de trabalho / Formatos</p><h1 className="mt-2 text-[28px] font-semibold tracking-[-0.04em] text-ink">Formatos e medidas</h1><p className="mt-1.5 text-sm text-slate-500">Configure dimensões finais, sangria, área segura e resolução.</p></div><button type="button" onClick={() => setEditor("new")} className="w-fit rounded-lg bg-ink px-4 py-2.5 text-[13px] font-medium text-white hover:bg-[#293a35]">+ Novo formato</button></header>
    {error && <p role="alert" className="mt-5 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}{notice && <p role="status" className="mt-5 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</p>}
    {loading ? <p className="mt-8 animate-pulse text-sm text-slate-400">Carregando formatos…</p> : <section className="mt-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{formats.map((format) => <FormatCard key={format.id} format={format} onEdit={() => setEditor(format)} onDelete={() => void deleteFormat(format)}/>)}</section>}
    {editor && <FormatEditor format={editor === "new" ? undefined : editor} onClose={() => setEditor(null)} onSave={saveFormat}/>}
  </main>;
}

function FormatCard({ format, onEdit, onDelete }: { format: PreparationFormat; onEdit: () => void; onDelete: () => void }) {
  const height = format.height_mm ?? format.width_mm;
  const cutWidth = format.width_mm + format.bleed_mm * 2;
  const cutHeight = height + format.bleed_mm * 2;
  return <article className="rounded-xl border border-line bg-white p-5">
    <div className="flex items-start gap-3"><div className="grid h-11 w-11 shrink-0 place-items-center rounded-lg bg-[#f3f6f3]"><div className={format.shape === "circular" ? "h-5 w-5 rounded-full border-2 border-accent" : "h-5 w-5 rounded-sm border-2 border-accent"}/></div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h2 className="truncate text-sm font-semibold text-ink">{format.name}</h2>{format.is_default && <span className="rounded-full bg-[#eef4f1] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-accent">Padrão</span>}</div><p className="mt-1 text-xs text-slate-500">{format.shape === "circular" ? "Circular" : "Retangular"} · {format.width_mm} × {height} mm</p></div></div>
    <dl className="mt-5 grid grid-cols-2 gap-x-3 gap-y-3 border-t border-line pt-4 text-xs"><div><dt className="text-slate-400">Área final</dt><dd className="mt-1 font-medium text-ink">{format.width_mm} × {height} mm</dd></div><div><dt className="text-slate-400">Corte com sangria</dt><dd className="mt-1 font-medium text-ink">{cutWidth} × {cutHeight} mm</dd></div><div><dt className="text-slate-400">Sangria por lado</dt><dd className="mt-1 font-medium text-ink">{format.bleed_mm} mm</dd></div><div><dt className="text-slate-400">Área segura</dt><dd className="mt-1 font-medium text-ink">{format.safe_margin_mm} mm por lado</dd></div><div><dt className="text-slate-400">Resolução</dt><dd className="mt-1 font-medium text-ink">{format.dpi} DPI</dd></div></dl>
    <div className="mt-4 flex justify-end gap-2 border-t border-line pt-3"><button type="button" onClick={onEdit} className="rounded-md px-3 py-1.5 text-xs font-medium text-accent hover:bg-[#eef4f1]">Editar</button>{!format.is_default && <button type="button" onClick={onDelete} className="rounded-md px-3 py-1.5 text-xs font-medium text-rose-600 hover:bg-rose-50">Excluir</button>}</div>
  </article>;
}

function FormatEditor({ format, onClose, onSave }: { format?: PreparationFormat; onClose: () => void; onSave: (input: FormatInput, formatId?: string) => Promise<void> }) {
  const [values, setValues] = useState<FormValues>(format ? {
    name: format.name, shape: format.shape, width_mm: String(format.width_mm), height_mm: String(format.height_mm ?? format.width_mm),
    bleed_mm: String(format.bleed_mm), safe_margin_mm: String(format.safe_margin_mm), dpi: String(format.dpi),
  } : emptyForm);
  const [saving, setSaving] = useState(false);
  const [localError, setLocalError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setLocalError("");
    const input: FormatInput = {
      name: values.name.trim(), shape: values.shape,
      width_mm: Number(values.width_mm),
      ...(values.shape === "rectangular" ? { height_mm: Number(values.height_mm) } : { height_mm: Number(values.width_mm) }),
      bleed_mm: Number(values.bleed_mm), safe_margin_mm: Number(values.safe_margin_mm), dpi: Number(values.dpi),
    };
    if (!input.name || Object.values(input).some((value) => typeof value === "number" && !Number.isFinite(value))) {
      setLocalError("Preencha o nome e as medidas com valores válidos."); return;
    }
    setSaving(true);
    try { await onSave(input, format?.id); }
    catch (reason) { setLocalError(reason instanceof Error ? reason.message : "Não foi possível salvar o formato."); }
    finally { setSaving(false); }
  }

  function set<K extends keyof FormValues>(key: K, value: FormValues[K]) { setValues((current) => ({ ...current, [key]: value })); }
  const inputClass = "mt-1.5 w-full rounded-lg border border-line px-3 py-2.5 text-sm text-ink outline-none focus:border-accent";
  return <div className="fixed inset-0 z-[60] grid place-items-center overflow-y-auto bg-ink/30 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="format-editor-title" className="my-6 w-full max-w-xl rounded-2xl border border-line bg-white p-6 shadow-xl"><div className="flex justify-between"><div><h2 id="format-editor-title" className="text-lg font-semibold text-ink">{format ? "Editar formato" : "Novo formato"}</h2><p className="mt-1 text-sm text-slate-500">As medidas são configuradas em milímetros.</p></div><button type="button" onClick={onClose} aria-label="Fechar" className="px-2 text-slate-400">×</button></div>
      <form onSubmit={submit} className="mt-5 space-y-4"><label className="block text-xs font-medium text-slate-600">Nome<input required maxLength={120} value={values.name} onChange={(event) => set("name", event.target.value)} className={inputClass}/></label>
        <label className="block text-xs font-medium text-slate-600">Geometria<select value={values.shape} onChange={(event) => set("shape", event.target.value as FormatShape)} className={`${inputClass} bg-white`}><option value="circular">Circular</option><option value="rectangular">Quadrado ou retangular</option></select></label>
        <div className="grid gap-3 sm:grid-cols-2"><label className="block text-xs font-medium text-slate-600">{values.shape === "circular" ? "Diâmetro final" : "Largura final"} (mm)<input required type="number" min="0.1" max="1000" step="0.1" value={values.width_mm} onChange={(event) => set("width_mm", event.target.value)} className={inputClass}/></label>{values.shape === "rectangular" && <label className="block text-xs font-medium text-slate-600">Altura final (mm)<input required type="number" min="0.1" max="1000" step="0.1" value={values.height_mm} onChange={(event) => set("height_mm", event.target.value)} className={inputClass}/></label>}</div>
        <div className="grid gap-3 sm:grid-cols-3"><label className="block text-xs font-medium text-slate-600">Sangria por lado (mm)<input required type="number" min="0" max="100" step="0.1" value={values.bleed_mm} onChange={(event) => set("bleed_mm", event.target.value)} className={inputClass}/></label><label className="block text-xs font-medium text-slate-600">Margem segura (mm)<input required type="number" min="0" max="100" step="0.1" value={values.safe_margin_mm} onChange={(event) => set("safe_margin_mm", event.target.value)} className={inputClass}/></label><label className="block text-xs font-medium text-slate-600">Resolução (DPI)<input required type="number" min="72" max="1200" step="1" value={values.dpi} onChange={(event) => set("dpi", event.target.value)} className={inputClass}/></label></div>
        <p className="rounded-lg bg-[#f7f8f6] px-3 py-2.5 text-xs leading-5 text-slate-500">Área de corte: {Number(values.width_mm || 0) + Number(values.bleed_mm || 0) * 2} × {Number((values.shape === "circular" ? values.width_mm : values.height_mm) || 0) + Number(values.bleed_mm || 0) * 2} mm, incluindo a sangria.</p>
        {localError && <p role="alert" className="text-xs text-rose-700">{localError}</p>}<div className="flex justify-end gap-2 pt-1"><button type="button" onClick={onClose} className="rounded-lg border border-line px-4 py-2.5 text-xs font-medium text-slate-600">Cancelar</button><button disabled={saving} className="rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white disabled:opacity-50">{saving ? "Salvando…" : "Salvar formato"}</button></div>
      </form>
    </section>
  </div>;
}
