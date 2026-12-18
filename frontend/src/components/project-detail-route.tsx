"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { ArtPreview } from "@/components/art-preview";
import { FrameEditorDialog } from "@/components/frame-editor-dialog";
import { MockupGallery } from "@/components/mockup-gallery";
import { PrintSheetPanel } from "@/features/sheets/print-sheet-panel";
import { ExportPackagePanel } from "@/features/exports/export-package-panel";
import { ImageSearchPanel } from "@/features/library/image-search-panel";
import { Icon } from "@/components/icon";
import { deleteMockup, deletePreparedItem, downloadAsset, enhanceArtWithProgress, generateMockups, getProject, linkArts, listArts, listFormats, listMockups, listPreparedItems, listPrintSheets, preparedAssetUrl, runPreparation, unlinkArt, uploadArts } from "@/lib/api";
import type { Art, Mockup, MockupStyle, PreparationFormat, PreparedItem, PrintSheet, ProjectDetail } from "@/types/api";

export function ProjectDetailRoute() {
  const params = useParams<{ projectId: string }>();
  // GitHub Pages serve 404.html (cópia desta página) para /projects/<id>:
  // nesse caso o id real vem do caminho da URL ou de ?id=.
  const projectId = (() => {
    if (params.projectId && params.projectId !== "__placeholder") return params.projectId;
    if (typeof window === "undefined") return params.projectId;
    const fromQuery = new URLSearchParams(window.location.search).get("id");
    if (fromQuery) return fromQuery;
    const parts = window.location.pathname.split("/").filter(Boolean);
    const idx = parts.indexOf("projects");
    return idx >= 0 && parts[idx + 1] ? decodeURIComponent(parts[idx + 1]) : params.projectId;
  })();
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [libraryArts, setLibraryArts] = useState<Art[]>([]);
  const [formats, setFormats] = useState<PreparationFormat[]>([]);
  const [prepared, setPrepared] = useState<PreparedItem[]>([]);
  const [mockups, setMockups] = useState<Mockup[]>([]);
  const [sheets, setSheets] = useState<PrintSheet[]>([]);
  const [formatId, setFormatId] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [projectSelectedArts, setProjectSelectedArts] = useState<string[]>([]);
  const [preparedSelected, setPreparedSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [preparingAll, setPreparingAll] = useState(false);
  const [preparingArt, setPreparingArt] = useState("");
  const [enhancingArtId, setEnhancingArtId] = useState("");
  const [generatingMockups, setGeneratingMockups] = useState(false);
  const [generatingMockupArt, setGeneratingMockupArt] = useState("");
  const [mockupStyle, setMockupStyle] = useState<MockupStyle>("studio_pin_duo");
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editingArt, setEditingArt] = useState<Art | null>(null);
  const [selectedMockupArts, setSelectedMockupArts] = useState<string[]>([]);

  const refresh = useCallback(async () => {
    const [details, arts, availableFormats, results, mockupResults, sheetResults] = await Promise.all([
      getProject(projectId), listArts(), listFormats(), listPreparedItems({ project_id: projectId }), listMockups({ project_id: projectId }), listPrintSheets(projectId),
    ]);
    setProject(details);
    document.title = `Botton Studio — ${details.name}`;
    setLibraryArts(arts);
    setFormats(availableFormats);
    setPrepared(results);
    setMockups(mockupResults);
    setSheets(sheetResults);
    setFormatId((current) => current || details.default_format || availableFormats[0]?.id || "");
  }, [projectId]);

  useEffect(() => {
    refresh().catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Não foi possível carregar o projeto.")).finally(() => setLoading(false));
  }, [refresh]);

  async function uploadToProject(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    if (!files.length) return;
    setUploading(true); setProgress(0); setError(""); setNotice("");
    try { await uploadArts(files, setProgress, projectId); await refresh(); setNotice(`${files.length} imagem(ns) adicionada(s) ao projeto.`); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível enviar as imagens."); }
    finally { setUploading(false); event.target.value = ""; }
  }

  async function attachSelected() {
    if (!selected.length) return;
    setError(""); setNotice("");
    try { await linkArts(projectId, selected); await refresh(); setSelected([]); setNotice("Artes vinculadas ao projeto."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível vincular as artes."); }
  }

  async function removeFromProject(art: Art) {
    if (!window.confirm(`Remover “${art.original_name}” deste projeto? A imagem continuará na biblioteca.`)) return;
    setError(""); setNotice("");
    try { await unlinkArt(projectId, art.id); await refresh(); setProjectSelectedArts((current) => current.filter((id) => id !== art.id)); setNotice("Imagem removida do projeto."); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover a imagem do projeto."); }
  }

  function toggleAllProjectArts() {
    if (!project) return;
    const projectArtIds = project.arts.map((art) => art.id);
    const allSelected = projectArtIds.every((id) => projectSelectedArts.includes(id));
    setProjectSelectedArts(allSelected ? [] : [...projectArtIds]);
  }

  async function removeSelectedFromProject() {
    const count = projectSelectedArts.length;
    if (!count) return;
    if (!window.confirm(`Remover ${count} ${count === 1 ? "imagem selecionada" : "imagens selecionadas"} deste projeto? Elas continuarão na biblioteca.`)) return;
    setError(""); setNotice("");
    try {
      for (const artId of projectSelectedArts) await unlinkArt(projectId, artId);
      await refresh();
      setProjectSelectedArts([]);
      setNotice(`${count} imagem(ns) removida(s) do projeto.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover as imagens do projeto."); }
  }

  async function removeAllFromProject() {
    if (!project) return;
    const count = project.arts.length;
    if (!count || !window.confirm(`Remover TODAS as ${count} ${count === 1 ? "arte" : "artes"} deste projeto? Elas continuarão na biblioteca.`)) return;
    setError(""); setNotice("");
    try {
      for (const art of project.arts) await unlinkArt(projectId, art.id);
      await refresh();
      setProjectSelectedArts([]);
      setNotice(`Todas as ${count} ${count === 1 ? "arte" : "artes"} foram removidas deste projeto.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover todas as artes do projeto."); }
  }

  function toggleAllPrepared() {
    const preparedIds = prepared.map((item) => item.id);
    const allSelected = preparedIds.every((id) => preparedSelected.includes(id));
    setPreparedSelected(allSelected ? [] : [...preparedIds]);
  }

  async function removeSelectedPrepared() {
    if (!preparedSelected.length) return;
    if (!window.confirm(`Remover ${preparedSelected.length} ${preparedSelected.length === 1 ? "preparação" : "preparações"} selecionadas?`)) return;
    setError(""); setNotice("");
    try {
      for (const preparedId of preparedSelected) await deletePreparedItem(preparedId);
      await refresh();
      setPreparedSelected([]);
      setNotice(`${preparedSelected.length} preparação(ões) removida(s).`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover as preparações selecionadas."); }
  }

  async function removeAllPrepared() {
    if (!prepared.length || !window.confirm(`Remover TODAS as ${prepared.length} preparações?`)) return;
    setError(""); setNotice("");
    try {
      for (const item of prepared) await deletePreparedItem(item.id);
      await refresh();
      setPreparedSelected([]);
      setNotice(`Todas as ${prepared.length} preparações foram removidas.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover as preparações."); }
  }

  function toggleAllMockupArts() {
    const availableIds = prepared
      .filter((item, index, items) => item.format_id === formatId && items.findIndex((candidate) => candidate.format_id === formatId && candidate.art_id === item.art_id) === index)
      .map((item) => item.art_id);
    const allSelected = availableIds.length > 0 && availableIds.every((id) => selectedMockupArts.includes(id));
    setSelectedMockupArts(allSelected ? [] : [...availableIds]);
  }

  async function deleteMockupItem(mockupId: string) {
    if (!window.confirm("Remover este mockup?")) return;
    setError(""); setNotice("");
    try {
      await deleteMockup(mockupId);
      setMockups((current) => current.filter((mockup) => mockup.id !== mockupId));
      setNotice("Mockup removido.");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover o mockup."); }
  }

  async function removeAllMockups() {
    if (!mockups.length || !window.confirm(`Remover TODOS os ${mockups.length} mockups?`)) return;
    setError(""); setNotice("");
    try {
      for (const mockup of mockups) await deleteMockup(mockup.id);
      setMockups([]);
      setNotice(`Todos os ${mockups.length} mockups foram removidos.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível remover os mockups."); }
  }

  async function prepare(artIds: string[], all = false) {
    if (!formatId || artIds.length === 0) return;
    setError(""); setNotice("");
    if (all) setPreparingAll(true); else setPreparingArt(artIds[0]);
    try {
      const results = await runPreparation({ art_ids: artIds, project_id: projectId, format_id: formatId, auto_enhance: true });
      await refresh();
      setNotice(`${results.length} ${results.length === 1 ? "arte preparada" : "artes preparadas"} com sucesso.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível preparar as artes."); }
    finally { setPreparingAll(false); setPreparingArt(""); }
  }

  async function generateMockupsFor(artIds: string[], all = false) {
    if (!formatId || artIds.length === 0) return;
    setError(""); setNotice("");
    if (all) setGeneratingMockups(true); else setGeneratingMockupArt(artIds[0]);
    try {
      const created = await generateMockups({ art_ids: artIds, project_id: projectId, format_id: formatId, style: mockupStyle });
      setMockups((current) => [...created, ...current]);
      setNotice(`${created.length} ${created.length === 1 ? "mockup gerado" : "mockups gerados"} com sucesso.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível gerar os mockups."); }
    finally { setGeneratingMockups(false); setGeneratingMockupArt(""); }
  }

  async function generateMockupForPreparation(item: PreparedItem) {
    setError(""); setNotice(""); setGeneratingMockupArt(item.id);
    try {
      const created = await generateMockups({ art_ids: [item.art_id], project_id: projectId, format_id: item.format_id, style: mockupStyle });
      setMockups((current) => [...created, ...current]);
      setNotice(`Mockup gerado com o enquadramento desta preparação: ${item.art_name}.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível gerar o mockup desta preparação."); }
    finally { setGeneratingMockupArt(""); }
  }

  async function enhanceProjectArt(art: Art, scale: 2 | 4) {
    setError(""); setNotice(""); setEnhancingArtId(art.id);
    try {
      const res = await enhanceArtWithProgress(art.id, { scale, sharpen: true, replace_original: false });
      await refresh();
      setNotice(`Versão melhorada criada: ${res.art.original_name} (${res.new_width} × ${res.new_height} px).`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível melhorar a imagem."); }
    finally { setEnhancingArtId(""); }
  }

  if (loading) return <main className="mx-auto max-w-[1240px] px-5 py-10 sm:px-8 lg:px-10"><p className="animate-pulse text-sm text-slate-400">Carregando projeto…</p></main>;
  if (!project) return <main className="mx-auto max-w-[1240px] px-5 py-10 sm:px-8 lg:px-10"><p role="alert" className="text-sm text-rose-700">{error || "Projeto não encontrado."}</p><Link href="/projects" className="mt-4 inline-block text-sm text-accent">Voltar para projetos</Link></main>;

  const availableArts = libraryArts.filter((art) => !project.arts.some((linked) => linked.id === art.id));
  const selectedFormat = formats.find((format) => format.id === formatId);
  const availablePreparedArts = prepared.filter((item, index, items) => item.format_id === formatId && items.findIndex((candidate) => candidate.format_id === formatId && candidate.art_id === item.art_id) === index);
  const formatLabel = project.default_format === "button_44mm" ? "Botton circular · 44 mm" : "Quadrado · 5 × 5 cm";
  return <main className="mx-auto max-w-[1240px] px-5 pb-12 pt-7 sm:px-8 lg:px-10 lg:pt-9">
    <header className="border-b border-line pb-6"><Link href="/projects" className="text-xs font-medium text-slate-400 hover:text-accent">Espaço de trabalho / Projetos</Link><h1 className="mt-2 text-[28px] font-semibold tracking-[-0.04em] text-ink">{project.name}</h1><div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500"><span>{formatLabel}</span>{project.description && <span>{project.description}</span>}</div></header>
    {error && <p role="alert" className="mt-5 rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>}{notice && <p role="status" className="mt-5 rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</p>}
    <section className="mt-7 rounded-xl border border-line bg-white p-5 sm:p-6"><div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center"><div><h2 className="text-sm font-semibold text-ink">Adicionar artes</h2><p className="mt-1 text-xs text-slate-500">Envie imagens direto para este projeto ou escolha artes da biblioteca.</p></div><label className={`inline-flex w-fit cursor-pointer items-center gap-2 rounded-lg bg-ink px-3.5 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] ${uploading ? "pointer-events-none opacity-50" : ""}`}><Icon name="plus" className="h-3.5 w-3.5"/>{uploading ? `Enviando… ${progress}%` : "Enviar imagens"}<input type="file" multiple accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp" onChange={uploadToProject} disabled={uploading} className="sr-only"/></label></div>
      {uploading && <progress value={progress} max={100} aria-label="Progresso do envio" className="mt-4 h-1.5 w-full accent-[#1f6b58]"/>}
      <ImageSearchPanel projects={[project]} defaultProjectId={projectId} onDownloaded={refresh} embedded/>
      {availableArts.length > 0 && <div className="mt-5 border-t border-line pt-4"><div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div className="flex flex-col gap-1.5 sm:flex-row sm:items-center"><p className="text-xs font-medium text-slate-600">Vincular da biblioteca</p><label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink"><input type="checkbox" checked={availableArts.length > 0 && availableArts.every((art) => selected.includes(art.id))} onChange={() => setSelected((current) => (availableArts.every((art) => current.includes(art.id)) ? [] : availableArts.map((art) => art.id)))} aria-label="Selecionar todas as artes da biblioteca" className="h-4 w-4 accent-[#1f6b58]"/>Selecionar todas ({availableArts.length})</label><span className="text-[11px] text-slate-500">{selected.length} selecionada(s)</span></div><button type="button" disabled={!selected.length || uploading} onClick={attachSelected} className="w-fit rounded-lg border border-line px-3 py-2 text-xs font-medium text-ink hover:bg-slate-50 disabled:opacity-40">Adicionar selecionadas ({selected.length})</button></div><div className="mt-3 flex max-h-48 flex-wrap gap-2 overflow-auto">{availableArts.map((art) => <label key={art.id} className="flex cursor-pointer items-center gap-2 rounded-lg border border-line px-3 py-2 text-xs text-slate-600"><input type="checkbox" checked={selected.includes(art.id)} onChange={(event) => setSelected((current) => event.target.checked ? [...current, art.id] : current.filter((id) => id !== art.id))} className="accent-[#1f6b58]"/><span className="max-w-48 truncate">{art.original_name}</span></label>)}</div></div>}
    </section>
    <section className="mt-8"><div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><h2 className="text-sm font-semibold text-ink">Artes do projeto</h2><p className="mt-1 text-xs text-slate-400">{project.arts.length} {project.arts.length === 1 ? "arte vinculada" : "artes vinculadas"}</p></div><div className="flex flex-wrap items-center gap-2"><Link href="/formats" className="text-xs font-medium text-accent hover:underline">Gerenciar formatos</Link><select aria-label="Formato para preparação" value={formatId} onChange={(event) => setFormatId(event.target.value)} className="rounded-lg border border-line bg-white px-3 py-2 text-xs text-ink" disabled={!formats.length}>{formats.map((format) => <option key={format.id} value={format.id}>{format.name}</option>)}</select><select aria-label="Estilo de mockup" value={mockupStyle} onChange={(event) => setMockupStyle(event.target.value as MockupStyle)} className="rounded-lg border border-line bg-white px-3 py-2 text-xs text-ink"><option value="studio_pin_duo">Estúdio duplo (com verso)</option><option value="studio_single">Estúdio frontal</option><option value="matte_soft">Fosco suave</option></select><button type="button" disabled={!project.arts.length || !selectedFormat || preparingAll || !!preparingArt} onClick={() => void prepare(project.arts.map((art) => art.id), true)} className="rounded-lg border border-line px-3 py-2 text-xs font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">{preparingAll ? "Preparando…" : "Preparar todas"}</button><button type="button" disabled={!project.arts.length || !selectedFormat || generatingMockups || !!generatingMockupArt} onClick={() => void generateMockupsFor(project.arts.map((art) => art.id), true)} className="rounded-lg bg-ink px-3 py-2 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-40">{generatingMockups ? "Gerando mockups…" : "Gerar mockups"}</button></div></div>
      {project.arts.length > 0 && <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between"><div className="flex items-center gap-3"><label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink"><input type="checkbox" checked={project.arts.every((art) => projectSelectedArts.includes(art.id))} onChange={toggleAllProjectArts} aria-label="Selecionar todas as artes do projeto" className="h-4 w-4 accent-[#1f6b58]"/>Selecionar todas ({project.arts.length})</label><span className="text-[11px] text-slate-500">{projectSelectedArts.length} selecionada(s)</span></div><div className="flex items-center gap-2"><button type="button" disabled={!projectSelectedArts.length} onClick={() => setProjectSelectedArts([])} className="text-xs font-medium text-slate-500 hover:text-ink disabled:opacity-40">Limpar seleção</button><button type="button" disabled={!projectSelectedArts.length} onClick={() => void removeSelectedFromProject()} className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-40">Remover selecionadas</button><button type="button" disabled={!project.arts.length} onClick={() => void removeAllFromProject()} className="rounded-lg bg-rose-900/90 px-3 py-2 text-xs font-medium text-white hover:bg-rose-800 disabled:opacity-40">Remover todas ({project.arts.length})</button></div></div>}
      <p className="mb-4 text-[11px] text-slate-400">O enquadramento centralizado preenche toda a área de corte, incluindo a sangria.</p>
      {project.arts.length ? <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">{project.arts.map((art) => <ArtPreview key={art.id} art={art}><button type="button" disabled={!selectedFormat || preparingAll || !!preparingArt || generatingMockups || !!generatingMockupArt} onClick={() => setEditingArt(art)} className="mt-3 w-full rounded-md border border-line px-2 py-2 text-[11px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">Editar enquadramento</button><div className="mt-1 flex gap-1"><button type="button" disabled={enhancingArtId === art.id} onClick={() => void enhanceProjectArt(art, 2)} className="flex-1 rounded-md border border-line px-2 py-1.5 text-[10px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">{enhancingArtId === art.id ? "Melhorando…" : "Melhorar IA 2×"}</button><button type="button" disabled={enhancingArtId === art.id} onClick={() => void enhanceProjectArt(art, 4)} className="rounded-md border border-line px-2 py-1.5 text-[10px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">4×</button></div><button type="button" disabled={!selectedFormat || preparingAll || !!preparingArt} onClick={() => void prepare([art.id])} className="mt-1 w-full rounded-md border border-line px-2 py-2 text-[11px] font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-40">{preparingArt === art.id ? "Preparando…" : "Preparar automaticamente"}</button><button type="button" disabled={!selectedFormat || generatingMockups || !!generatingMockupArt} onClick={() => void generateMockupsFor([art.id])} className="mt-1 w-full rounded-md bg-[#eef4f1] px-2 py-2 text-[11px] font-medium text-accent hover:bg-[#e1ebe5] disabled:opacity-40">{generatingMockupArt === art.id ? "Gerando…" : "Gerar mockup"}</button><button type="button" onClick={() => void removeFromProject(art)} className="mt-1 w-full rounded-md px-2 py-2 text-[11px] font-medium text-rose-600 hover:bg-rose-50">Remover do projeto</button></ArtPreview>)}</div> : <div className="rounded-xl border border-dashed border-[#cfd8d2] bg-white px-6 py-12 text-center"><p className="text-sm font-medium text-ink">Este projeto ainda não tem artes</p><p className="mt-1 text-xs text-slate-500">Envie imagens ou vincule itens da biblioteca.</p></div>}
    </section>
    {prepared.length > 0 && <section className="mt-9"><div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><h2 className="text-sm font-semibold text-ink">Preparações</h2><p className="mt-1 text-xs text-slate-400">Imagens dimensionadas com o formato e a resolução selecionados. O mockup usa o enquadramento da preparação mais recente.</p></div><div className="flex flex-wrap items-center gap-2"><label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink"><input type="checkbox" checked={prepared.length > 0 && prepared.every((item) => preparedSelected.includes(item.id))} onChange={toggleAllPrepared} aria-label="Selecionar todas as preparações" className="h-4 w-4 accent-[#1f6b58]"/>Selecionar todas ({prepared.length})</label><span className="text-[11px] text-slate-500">{preparedSelected.length} selecionada(s)</span><button type="button" disabled={!preparedSelected.length} onClick={() => setPreparedSelected([])} className="text-xs font-medium text-slate-500 hover:text-ink disabled:opacity-40">Limpar seleção</button><button type="button" disabled={!preparedSelected.length} onClick={() => void removeSelectedPrepared()} className="rounded-lg bg-rose-600 px-3 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-40">Remover selecionadas</button><button type="button" disabled={!prepared.length} onClick={() => void removeAllPrepared()} className="rounded-lg bg-rose-900/90 px-3 py-2 text-xs font-medium text-white hover:bg-rose-800 disabled:opacity-40">Remover todas ({prepared.length})</button></div></div><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{prepared.filter((item, index, items) => items.findIndex((candidate) => candidate.art_id === item.art_id && candidate.format_id === item.format_id) === index).map((item) => <PreparedCard key={item.id} item={item} selected={preparedSelected.includes(item.id)} onToggle={() => setPreparedSelected((current) => current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id])} onGenerate={() => void generateMockupForPreparation(item)} generating={generatingMockupArt === item.id}/>)}</div></section>}
    <PrintSheetPanel projectId={projectId} prepared={prepared} sheets={sheets} onSheetCreated={(created) => setSheets((current) => [created, ...current])}/>
    <section className="mt-9"><div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between"><div><h2 className="text-sm font-semibold text-ink">Mockups realistas</h2><p className="mt-1 text-xs text-slate-400">Gerados sempre a partir das preparações atuais, sem as guias. Se ainda não houver preparação para a arte e o formato, ela será criada com o enquadramento salvo.</p></div><div className="flex flex-wrap items-center gap-2"><label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink"><input type="checkbox" checked={availablePreparedArts.length > 0 && availablePreparedArts.every((item) => selectedMockupArts.includes(item.art_id))} onChange={toggleAllMockupArts} aria-label="Selecionar todas as preparações" className="h-4 w-4 accent-[#1f6b58]"/>Selecionar todas ({availablePreparedArts.length})</label><span className="text-[11px] text-slate-500">{selectedMockupArts.length} selecionada(s)</span><button type="button" disabled={!selectedMockupArts.length} onClick={() => setSelectedMockupArts([])} className="text-xs font-medium text-slate-500 hover:text-ink disabled:opacity-40">Limpar seleção</button></div></div>
  {(() => {
    return availablePreparedArts.length > 0 ? <div className="mb-4 rounded-lg border border-line bg-white p-4"><p className="text-xs font-medium text-ink">Preparações disponíveis neste formato</p><div className="mt-3 flex flex-wrap gap-2">{availablePreparedArts.map((item) => <label key={item.id} className="flex items-center gap-2 rounded-md border border-line px-2.5 py-2 text-[11px] text-slate-600"><input type="checkbox" checked={selectedMockupArts.includes(item.art_id)} onChange={(event) => setSelectedMockupArts((current) => event.target.checked ? [...current, item.art_id] : current.filter((id) => id !== item.art_id))} className="accent-[#1f6b58]"/><span className="max-w-48 truncate">{item.art_name}</span></label>)}</div><button type="button" disabled={!selectedMockupArts.length || generatingMockups || !!generatingMockupArt} onClick={() => void generateMockupsFor(selectedMockupArts)} className="mt-3 rounded-lg bg-ink px-3 py-2 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-40">{generatingMockups ? "Gerando mockups…" : "Gerar mockups das selecionadas"}</button></div> : <p className="mb-4 rounded-lg border border-dashed border-line bg-white px-4 py-3 text-xs text-slate-500">Ainda não há preparações neste formato. Gere um mockup pela lista de artes para criar a preparação automaticamente.</p>;
  })()}
  <MockupGallery mockups={mockups} onDelete={deleteMockupItem}/>
  {mockups.length > 0 && <div className="mt-4 flex items-center gap-2"><button type="button" onClick={() => void removeAllMockups()} className="text-xs font-medium text-rose-600 hover:bg-rose-50 rounded-md px-2.5 py-2">Apagar todos os mockups ({mockups.length})</button></div>}
</section>
    <ExportPackagePanel projectId={projectId} sheets={sheets} prepared={prepared} mockups={mockups}/>
    {editingArt && selectedFormat && <FrameEditorDialog art={editingArt} format={selectedFormat} projectId={projectId} onClose={() => setEditingArt(null)} onEnhanced={() => { void refresh(); }} onSaved={(item) => { setPrepared((current) => [item, ...current.filter((existing) => existing.id !== item.id)]); setNotice("Enquadramento salvo e preparação atualizada."); setError(""); }}/>} 
  </main>;
}

function PreparedCard({ item, onGenerate, generating, selected, onToggle }: { item: PreparedItem; onGenerate: () => void; generating: boolean; selected: boolean; onToggle: () => void }) {
  const [guides, setGuides] = useState(false);
  return <article className="overflow-hidden rounded-xl border border-line bg-white"><div className="relative flex aspect-square items-center justify-center bg-[#f3f5f3] p-3"><img src={preparedAssetUrl(guides ? item.guides_url : item.image_url)} alt={guides ? `Prévia de ${item.art_name} com guias` : `Arte preparada: ${item.art_name}`} className="max-h-full max-w-full object-contain"/><input type="checkbox" checked={selected} onChange={onToggle} className="absolute top-2 right-2 accent-[#1f6b58] h-4 w-4"/></div><div className="p-4"><div className="flex flex-wrap items-start justify-between gap-2"><div><h3 className="text-xs font-semibold text-ink">{item.art_name}</h3><p className="mt-1 text-[11px] text-slate-500">{item.format_name} · {item.dpi} DPI</p></div><div className="flex rounded-md border border-line p-0.5"><button type="button" onClick={() => setGuides(false)} aria-pressed={!guides} className={`rounded px-2 py-1 text-[10px] ${!guides ? "bg-[#eef4f1] text-accent" : "text-slate-500"}`}>Arte</button><button type="button" onClick={() => setGuides(true)} aria-pressed={guides} className={`rounded px-2 py-1 text-[10px] ${guides ? "bg-[#eef4f1] text-accent" : "text-slate-500"}`}>Guias</button></div></div>
    <div className="mt-3 space-y-1.5 text-[10px] text-slate-500"><p><span className="font-medium text-ink">Área segura:</span> {dimensionLabel(item.safe_area)}</p><p><span className="font-medium text-ink">Área final:</span> {dimensionLabel(item.final_area)}</p><p><span className="font-medium text-ink">Corte com sangria:</span> {dimensionLabel(item.cut_area)}</p></div>
    <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-[9px] text-slate-500"><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-red-500"/>Corte</span><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-amber-500"/>Área final</span><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-green-600"/>Área segura</span></div>
    {item.low_resolution && <p role="status" className="mt-3 rounded-md bg-amber-50 px-2.5 py-2 text-[10px] leading-4 text-amber-900">Baixa resolução: {item.warning}</p>}
    {item.has_exposed_area && <p role="status" className="mt-2 rounded-md bg-amber-50 px-2.5 py-2 text-[10px] leading-4 text-amber-900">Cobertura: {item.coverage_warning}</p>}
    <div className="mt-4 flex gap-2"><button type="button" onClick={onGenerate} disabled={generating} className="flex-1 rounded-md bg-ink px-3 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:cursor-wait disabled:opacity-50">{generating ? "Gerando mockup…" : "Gerar mockup desta preparação"}</button><button type="button" onClick={() => void downloadAsset(preparedAssetUrl(guides ? item.guides_url : item.image_url), guides ? item.guides_filename : item.image_filename)} className="rounded-md border border-line px-3 py-2.5 text-xs font-medium text-accent hover:bg-slate-50">Baixar PNG</button></div>
  </div></article>;
}

function dimensionLabel(value: PreparedItem["cut_area"]): string {
  return `${value.width_mm} × ${value.height_mm} mm · ${value.width_px} × ${value.height_px} px`;
}

