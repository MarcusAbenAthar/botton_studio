"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { ArtPreview } from "@/components/art-preview";
import { Icon } from "@/components/icon";
import { ImageSearchPanel } from "@/features/library/image-search-panel";
import { downloadAsset, enhanceArtWithProgress, linkArts, listArts, listProjects, originalUrl, removeAllArts, removeArt, removeArts, uploadArts } from "@/lib/api";
import type { Art, Project } from "@/types/api";

export function LibraryPage() {
  const [arts, setArts] = useState<Art[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [projectByArt, setProjectByArt] = useState<Record<string, string>>({});
  const [selectedArtIds, setSelectedArtIds] = useState<string[]>([]);
  const [deletingArts, setDeletingArts] = useState(false);
  const [deletingAllArts, setDeletingAllArts] = useState(false);
  const [enhancingArtId, setEnhancingArtId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async (term = search) => {
    const [artList, projectList] = await Promise.all([listArts(term), listProjects()]);
    setArts(artList);
    setProjects(projectList);
  }, [search]);

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      refresh().catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Não foi possível carregar a biblioteca.")).finally(() => setLoading(false));
    }, search ? 250 : 0);
    return () => window.clearTimeout(timeout);
  }, [refresh, search]);

  async function handleFiles(files: File[]) {
    if (!files.length) return;
    setUploading(true); setProgress(0); setError(""); setNotice("");
    try {
      const uploaded = await uploadArts(files, setProgress);
      await refresh();
      setNotice(`${uploaded.length} ${uploaded.length === 1 ? "imagem adicionada" : "imagens adicionadas"} à biblioteca.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível enviar as imagens.");
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  function onInputChange(event: ChangeEvent<HTMLInputElement>) {
    void handleFiles(Array.from(event.target.files ?? []));
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault(); setDragging(false);
    void handleFiles(Array.from(event.dataTransfer.files));
  }

  async function deleteArtwork(art: Art) {
    if (!window.confirm(`Excluir “${art.original_name}” da biblioteca? Ela também será removida dos projetos vinculados.`)) return;
    setError(""); setNotice("");
    try { await removeArt(art.id); setSelectedArtIds((current) => current.filter((id) => id !== art.id)); await refresh(); setNotice("Arte removida da biblioteca."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível excluir a arte."); }
  }

  function toggleAllVisibleArts() {
    const visibleIds = arts.map((art) => art.id);
    const allVisibleSelected = visibleIds.every((id) => selectedArtIds.includes(id));
    setSelectedArtIds((current) => allVisibleSelected
      ? current.filter((id) => !visibleIds.includes(id))
      : [...new Set([...current, ...visibleIds])]);
  }

  async function deleteSelectedArts() {
    const count = selectedArtIds.length;
    if (!count || !window.confirm(`Excluir ${count} ${count === 1 ? "imagem selecionada" : "imagens selecionadas"} da biblioteca? Elas também serão removidas dos projetos vinculados.`)) return;
    setDeletingArts(true); setError(""); setNotice("");
    try {
      const result = await removeArts(selectedArtIds);
      setSelectedArtIds([]);
      await refresh();
      setNotice(`${result.deleted} ${result.deleted === 1 ? "imagem excluída" : "imagens excluídas"} da biblioteca e dos projetos vinculados.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível excluir as imagens selecionadas."); }
    finally { setDeletingArts(false); }
  }

  async function deleteAllArts() {
    if (!arts.length || !window.confirm(`Excluir TODAS as ${arts.length} ${arts.length === 1 ? "arte" : "artes"} da biblioteca? Elas também serão removidas dos projetos vinculados.`)) return;
    setDeletingAllArts(true); setError(""); setNotice("");
    try {
      const result = await removeAllArts();
      setSelectedArtIds([]);
      await refresh();
      setNotice(`${result.deleted} ${result.deleted === 1 ? "arte excluída" : "artes excluídas"} de toda a biblioteca.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível excluir todas as artes."); }
    finally { setDeletingAllArts(false); }
  }

  async function attachToProject(art: Art) {
    const projectId = projectByArt[art.id];
    if (!projectId) return;
    setError(""); setNotice("");
    try { await linkArts(projectId, [art.id]); setNotice(`Arte vinculada ao projeto ${projects.find((project) => project.id === projectId)?.name ?? "selecionado"}.`); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível vincular a arte."); }
  }

  async function enhanceArtwork(art: Art, scale: 2 | 4) {
    setEnhancingArtId(art.id); setError(""); setNotice("");
    try {
      const res = await enhanceArtWithProgress(art.id, { scale, sharpen: true, replace_original: false });
      await refresh();
      setNotice(`Imagem ampliada para ${res.new_width} × ${res.new_height} px (${res.engine === "realesrgan_onnx" ? "IA Real-ESRGAN" : "Alta qualidade"}).`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível melhorar a imagem.");
    } finally {
      setEnhancingArtId("");
    }
  }

  return <main className="mx-auto max-w-[1240px] px-5 pb-12 pt-7 sm:px-8 lg:px-10 lg:pt-9">
    <header className="border-b border-line pb-6"><p className="text-xs font-medium text-slate-400">Espaço de trabalho / Biblioteca de artes</p><h1 className="mt-2 text-[28px] font-semibold tracking-[-0.04em] text-ink">Biblioteca de artes</h1><p className="mt-1.5 text-sm text-slate-500">Envie, encontre e organize suas imagens.</p></header>
    {error && <p role="alert" className="mt-5 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}{notice && <p role="status" className="mt-5 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</p>}
    <div onDragEnter={(event) => { event.preventDefault(); setDragging(true); }} onDragOver={(event) => event.preventDefault()} onDragLeave={(event) => { if (event.currentTarget === event.target) setDragging(false); }} onDrop={onDrop} className={`mt-6 rounded-xl border border-dashed px-5 py-8 text-center transition-colors sm:py-10 ${dragging ? "border-accent bg-[#eef4f1]" : "border-[#cfd8d2] bg-white"}`}>
      <div className="mx-auto grid h-11 w-11 place-items-center rounded-xl bg-[#f3f6f3] text-accent"><Icon name="image" className="h-5 w-5"/></div><h2 className="mt-3 text-sm font-semibold text-ink">Upload em lote</h2><p className="mt-1 text-xs text-slate-500">Arraste imagens para esta área ou selecione arquivos PNG, JPG e WEBP.</p>
      <button type="button" disabled={uploading} onClick={() => inputRef.current?.click()} className="mt-4 rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-50">{uploading ? `Enviando… ${progress}%` : "Selecionar imagens"}</button><input ref={inputRef} type="file" multiple accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" onChange={onInputChange} className="sr-only"/>
      {uploading && <progress value={progress} max={100} aria-label="Progresso do envio" className="mx-auto mt-4 block h-1.5 w-full max-w-md accent-[#1f6b58]"/>}
    </div>
    <ImageSearchPanel projects={projects} onDownloaded={refresh}/>
    <section className="mt-8"><div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><h2 className="text-sm font-semibold text-ink">Suas imagens</h2><p className="mt-1 text-xs text-slate-400">{loading ? "Carregando…" : `${arts.length} ${arts.length === 1 ? "arte" : "artes"}`}</p></div><label className="text-xs font-medium text-slate-500">Buscar pelo nome<input value={search} onChange={(event) => { setSearch(event.target.value); setSelectedArtIds([]); }} placeholder="Digite um nome…" className="mt-1.5 block w-full rounded-lg border border-line bg-white px-3 py-2 text-xs text-ink outline-none focus:border-accent sm:w-64"/></label></div>
      {!loading && arts.length > 0 && <div className="mb-4 flex flex-col gap-3 rounded-lg border border-line bg-white px-4 py-3 sm:flex-row sm:items-center sm:justify-between"><div className="flex items-center gap-3"><label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink"><input type="checkbox" checked={arts.every((art) => selectedArtIds.includes(art.id))} onChange={toggleAllVisibleArts} aria-label="Selecionar todas as imagens visíveis" className="h-4 w-4 accent-[#1f6b58]"/>Selecionar todas ({arts.length})</label><span className="text-[11px] text-slate-500">{selectedArtIds.length} selecionada(s)</span></div><div className="flex items-center gap-3"><button type="button" disabled={!selectedArtIds.length || deletingArts} onClick={() => setSelectedArtIds([])} className="text-xs font-medium text-slate-500 hover:text-ink disabled:opacity-40">Limpar seleção</button><button type="button" disabled={!selectedArtIds.length || deletingArts} onClick={() => void deleteSelectedArts()} className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-40">{deletingArts ? "Excluindo…" : `Excluir selecionadas (${selectedArtIds.length})`}</button><button type="button" disabled={!arts.length || deletingAllArts} onClick={() => void deleteAllArts()} className="rounded-lg bg-rose-900/90 px-3 py-2 text-xs font-medium text-white hover:bg-rose-800 disabled:opacity-40">{deletingAllArts ? "Excluindo…" : `Apagar todas as artes (${arts.length})`}</button></div></div>}
      {loading ? <p className="py-10 text-center text-sm text-slate-400">Carregando biblioteca…</p> : arts.length ? <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{arts.map((art) => <ArtPreview key={art.id} art={art}><label className="mt-3 flex cursor-pointer items-center gap-2 text-[10px] font-medium text-slate-600"><input type="checkbox" checked={selectedArtIds.includes(art.id)} onChange={(event) => setSelectedArtIds((current) => event.target.checked ? [...current, art.id] : current.filter((id) => id !== art.id))} aria-label={`Selecionar ${art.original_name}`} className="h-4 w-4 accent-[#1f6b58]"/>Selecionar imagem</label><div className="mt-2 flex items-center gap-2"><select aria-label={`Projeto para ${art.original_name}`} value={projectByArt[art.id] ?? ""} onChange={(event) => setProjectByArt((current) => ({ ...current, [art.id]: event.target.value }))} className="min-w-0 flex-1 rounded-md border border-line bg-white px-2 py-1.5 text-[10px] text-slate-600" disabled={!projects.length}><option value="">{projects.length ? "Vincular a projeto" : "Crie um projeto"}</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select><button type="button" disabled={!projectByArt[art.id]} onClick={() => void attachToProject(art)} aria-label={`Vincular ${art.original_name}`} className="rounded-md border border-line px-2 py-1.5 text-[10px] font-medium text-ink hover:bg-slate-50 disabled:opacity-40">Vincular</button></div><div className="mt-2 flex items-center gap-1.5"><button type="button" disabled={enhancingArtId === art.id} onClick={() => void enhanceArtwork(art, 2)} className="flex-1 rounded-md border border-line px-2 py-1.5 text-[10px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">{enhancingArtId === art.id ? "Melhorando…" : "IA 2×"}</button><button type="button" disabled={enhancingArtId === art.id} onClick={() => void enhanceArtwork(art, 4)} className="rounded-md border border-line px-2 py-1.5 text-[10px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">4×</button><button type="button" onClick={() => void downloadAsset(originalUrl(art), art.original_name)} className="rounded-md border border-line px-2 py-1.5 text-[10px] font-medium text-slate-600 hover:bg-slate-50">Baixar</button></div><div className="mt-2 flex items-center justify-between">{art.project_ids.length ? <Link href={`/projects/${art.project_ids[0]}`} className="truncate text-[10px] text-accent hover:underline">{art.project_ids.length} projeto(s)</Link> : <span className="truncate text-[10px] text-slate-400">Sem vínculo</span>}<button type="button" disabled={deletingArts} onClick={() => void deleteArtwork(art)} aria-label={`Excluir ${art.original_name}`} className="px-2 py-1 text-[10px] text-rose-600 hover:bg-rose-50 disabled:opacity-40">Excluir imagem</button></div></ArtPreview>)}</div> : <div className="rounded-xl border border-dashed border-[#cfd8d2] bg-white px-6 py-12 text-center"><p className="text-sm font-medium text-ink">{search ? "Nenhuma arte encontrada" : "Sua biblioteca está vazia"}</p><p className="mt-1 text-xs text-slate-500">{search ? "Tente buscar por outro nome." : "As imagens enviadas aparecerão aqui."}</p></div>}
    </section>
  </main>;
}
