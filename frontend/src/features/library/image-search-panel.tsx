"use client";

import { useEffect, useMemo, useState, type ClipboardEvent } from "react";
import { downloadImages, searchImages, uploadArts } from "@/lib/api";
import type { ImageCandidate, Project, SearchProvider, SearchSourceMode } from "@/types/api";

type Props = { projects: Project[]; onDownloaded: () => Promise<void>; defaultProjectId?: string; embedded?: boolean };

type SourceChoice = SearchSourceMode | `provider:${SearchProvider}`;

export function ImageSearchPanel({ projects, onDownloaded, defaultProjectId = "", embedded = false }: Props) {
  const [query, setQuery] = useState("");
  const [sourceChoice, setSourceChoice] = useState<SourceChoice>("all");
  const [limit, setLimit] = useState(40);
  const [orientation, setOrientation] = useState("");
  const [minimumWidth, setMinimumWidth] = useState("");
  const [targetProject, setTargetProject] = useState(defaultProjectId);
  const [directUrls, setDirectUrls] = useState("");
  const [results, setResults] = useState<ImageCandidate[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [searching, setSearching] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [failures, setFailures] = useState<string[]>([]);
  const selectedItems = useMemo(() => results.filter((item) => selectedIds.includes(item.id)), [results, selectedIds]);
  const directItems = directUrls.split(/\r?\n/).map((url) => url.trim()).filter(Boolean).map((url) => ({ url }));

  useEffect(() => {
    if (defaultProjectId) setTargetProject(defaultProjectId);
  }, [defaultProjectId]);

  async function runSearch() {
    setSearching(true); setError(""); setFeedback(""); setWarnings([]); setSelectedIds([]);
    const isProvider = sourceChoice.startsWith("provider:");
    const provider = isProvider ? (sourceChoice.slice("provider:".length) as SearchProvider) : undefined;
    const sourceMode = isProvider ? undefined : (sourceChoice as SearchSourceMode);
    try {
      const response = await searchImages({
        query, limit,
        ...(sourceMode ? { source_mode: sourceMode } : {}),
        ...(provider ? { providers: [provider] } : {}),
        ...(orientation ? { orientation: orientation as "landscape" | "portrait" | "square" } : {}),
        ...(minimumWidth ? { minimum_width: Number(minimumWidth) } : {}),
      });
      setResults(response.results); setWarnings(response.warnings);
      setFeedback(`${response.results.length} imagens encontradas.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível buscar imagens."); }
    finally { setSearching(false); }
  }

  function toggleAll() {
    setSelectedIds(selectedIds.length === results.length ? [] : results.map((item) => item.id));
  }

  async function downloadSelected() {
    const items = [
      ...selectedItems.map((item) => ({ url: item.image_url, title: item.title, source: item.source })),
      ...directItems,
    ];
    if (!items.length) return;
    setDownloading(true); setError(""); setFeedback(""); setFailures([]);
    try {
      const response = await downloadImages({ items, ...(targetProject ? { project_id: targetProject } : {}) });
      await onDownloaded();
      setFeedback(`${response.succeeded} imagem(ns) baixada(s) e adicionada(s)${targetProject ? " ao projeto" : " à biblioteca"}; ${response.failed} falha(s).`);
      setFailures(response.results.filter((item) => !item.success).map((item) => `${item.url}: ${item.error ?? "Falha no download."}`));
      if (response.succeeded > 0) setDirectUrls("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível baixar as imagens selecionadas."); }
    finally { setDownloading(false); }
  }

  async function uploadClipboardFiles(files: File[]) {
    if (!files.length) return;
    setDownloading(true); setError(""); setFeedback(""); setFailures([]);
    try {
      const uploaded = await uploadArts(files, undefined, targetProject || undefined);
      await onDownloaded();
      setFeedback(`${uploaded.length} imagem(ns) colada(s) e adicionada(s)${targetProject ? " ao projeto" : " à biblioteca"}.`);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível enviar a imagem colada."); }
    finally { setDownloading(false); }
  }

  function handlePaste(event: ClipboardEvent<HTMLElement>) {
    const imageFiles = Array.from(event.clipboardData.items)
      .filter((item) => item.kind === "file" && item.type.startsWith("image/"))
      .map((item) => item.getAsFile())
      .filter((file): file is File => file !== null)
      .map((file, index) => {
        if (file.name && file.name !== "image.png") return file;
        const ext = file.type === "image/jpeg" ? ".jpg" : file.type === "image/webp" ? ".webp" : ".png";
        return new File([file], `colada_${Date.now()}_${index + 1}${ext}`, { type: file.type || "image/png" });
      });
    if (!imageFiles.length) return;
    event.preventDefault();
    void uploadClipboardFiles(imageFiles);
  }

  const pinterestUrl = query.trim()
    ? `https://www.pinterest.com/search/pins/?q=${encodeURIComponent(query.trim())}`
    : "https://www.pinterest.com/";

  return <section onPaste={handlePaste} className={embedded ? "mt-5 border-t border-line pt-4" : "mt-6 rounded-xl border border-line bg-white p-5 sm:p-6"}>
    <div><h2 className="text-sm font-semibold text-ink">Buscar e baixar imagens da internet</h2><p className="mt-1 text-xs text-slate-500">Busque em fontes abertas (sem chave), via APIs do .env, ou cole links do Pinterest, URLs de imagem ou pressione Ctrl+V com uma imagem copiada.</p></div>
    {error && <p role="alert" className="mt-4 rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}{feedback && <p role="status" className="mt-4 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{feedback}</p>}
    {warnings.map((warning) => <p key={warning} role="status" className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900">{warning}</p>)}
    {failures.length > 0 && <ul className="mt-3 space-y-1 rounded-md bg-amber-50 px-3 py-2 text-[10px] text-amber-900">{failures.map((failure) => <li key={failure} className="break-all">{failure}</li>)}</ul>}
    <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
      <label className="text-[11px] font-medium text-slate-600 lg:col-span-2">Termo<input value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") void runSearch(); }} placeholder="Ex.: Solo Leveling, Jujutsu, floral" className="mt-1 block w-full rounded-lg border border-line px-3 py-2 text-xs"/></label>
      <label className="text-[11px] font-medium text-slate-600">Fonte<select value={sourceChoice} onChange={(event) => setSourceChoice(event.target.value as SourceChoice)} className="mt-1 block w-full rounded-lg border border-line bg-white px-3 py-2 text-xs"><option value="all">Todas (abertas + APIs)</option><option value="open">Apenas abertas (sem chave)</option><option value="api">Apenas APIs (.env)</option><option value="provider:wallhaven">Wallhaven (Anime/Arte · Aberto)</option><option value="provider:openverse">Openverse (Aberto)</option><option value="provider:wikimedia">Wikimedia Commons (Aberto)</option><option value="provider:pinterest">Pinterest (Token .env)</option><option value="provider:pexels">Pexels (API .env)</option><option value="provider:pixabay">Pixabay (API .env)</option><option value="provider:unsplash">Unsplash (API .env)</option></select></label>
      <label className="text-[11px] font-medium text-slate-600">Quantidade<select value={limit} onChange={(event) => setLimit(Number(event.target.value))} className="mt-1 block w-full rounded-lg border border-line bg-white px-3 py-2 text-xs"><option value={20}>20 imagens</option><option value={40}>40 imagens</option><option value={50}>50 imagens</option><option value={100}>100 imagens</option></select></label>
      <label className="text-[11px] font-medium text-slate-600">Orientação<select value={orientation} onChange={(event) => setOrientation(event.target.value)} className="mt-1 block w-full rounded-lg border border-line bg-white px-3 py-2 text-xs"><option value="">Todas</option><option value="landscape">Paisagem</option><option value="portrait">Retrato</option><option value="square">Quadrada</option></select></label>
      <label className="text-[11px] font-medium text-slate-600">Largura mínima<input type="number" min={1} value={minimumWidth} onChange={(event) => setMinimumWidth(event.target.value)} placeholder="px" className="mt-1 block w-full rounded-lg border border-line px-3 py-2 text-xs"/></label>
    </div>
    <div className="mt-3 flex flex-wrap items-center gap-2">
      <button type="button" disabled={searching || !query.trim()} onClick={() => void runSearch()} className="rounded-lg border border-line px-4 py-2 text-xs font-medium text-ink hover:bg-slate-50 disabled:opacity-40">{searching ? "Buscando…" : "Buscar imagens"}</button>
      <a href={pinterestUrl} target="_blank" rel="noreferrer" className="rounded-lg border border-line px-3.5 py-2 text-xs font-medium text-accent hover:bg-[#eef4f1]">Abrir busca no Pinterest ↗</a>
    </div>
    {results.length > 0 && <>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4"><p className="text-xs text-slate-500">{selectedIds.length} de {results.length} selecionadas</p><div className="flex gap-2"><button type="button" onClick={toggleAll} className="text-[11px] font-medium text-accent hover:underline">{selectedIds.length === results.length ? "Limpar seleção" : "Selecionar todas"}</button></div></div>
      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">{results.map((item) => <label key={item.id} className={`overflow-hidden rounded-lg border ${selectedIds.includes(item.id) ? "border-accent ring-1 ring-accent" : "border-line"}`}><div className="relative aspect-square bg-slate-100"><img src={item.preview_url} alt={item.title} loading="lazy" className="h-full w-full object-cover"/><input type="checkbox" checked={selectedIds.includes(item.id)} onChange={(event) => setSelectedIds((current) => event.target.checked ? [...current, item.id] : current.filter((id) => id !== item.id))} aria-label={`Selecionar ${item.title}`} className="absolute left-2 top-2 h-4 w-4 accent-[#1f6b58]"/></div><div className="p-2"><p className="truncate text-[10px] font-medium text-ink">{item.title}</p><p className="mt-0.5 text-[9px] text-slate-500">{item.width} × {item.height} px · {item.source}</p></div></label>)}</div>
    </>}
    <div className="mt-5 grid gap-3 border-t border-line pt-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
      <label className="text-[11px] font-medium text-slate-600">Baixar por URL ou link de Pin (um por linha)<textarea value={directUrls} onChange={(event) => setDirectUrls(event.target.value)} rows={2} placeholder={"https://www.pinterest.com/pin/123456/\nhttps://exemplo.com/imagem.png"} className="mt-1 block w-full rounded-lg border border-line px-3 py-2 text-xs"/></label>
      <label className="text-[11px] font-medium text-slate-600">Salvar em<select value={targetProject} onChange={(event) => setTargetProject(event.target.value)} className="mt-1 block w-full rounded-lg border border-line bg-white px-3 py-2 text-xs"><option value="">Biblioteca de artes</option>{projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>
      <button type="button" disabled={downloading || (!selectedIds.length && !directItems.length)} onClick={() => void downloadSelected()} className="rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-40">{downloading ? `Baixando ${selectedItems.length + directItems.length} imagem(ns)…` : "Baixar selecionadas"}</button>
    </div>
    <p className="mt-2 text-[11px] text-slate-400">Dica: você também pode copiar qualquer imagem (botão direito &gt; Copiar imagem) e pressionar Ctrl+V nesta seção para enviá-la na hora.</p>
    {downloading && <progress aria-label="Download de imagens em andamento" className="mt-3 h-1.5 w-full accent-[#1f6b58]"/>}
  </section>;
}
