"use client";

import { useEffect, useRef, useState } from "react";
import { FrameCanvas } from "@/components/frame-canvas";
import { enhanceArtWithProgress, getFrame, getSmartCrop, listPreparedItems, preparedAssetUrl, saveFrame } from "@/lib/api";
import type { Art, BleedFillMode, EnhanceModel, FrameTransform, PreparationFormat, PreparedItem, SmartCropPreset } from "@/types/api";

const automaticFrame: FrameTransform = { offset_x_norm: 0, offset_y_norm: 0, scale: 1, rotation_deg: 0 };
const MIN_SCALE = 0.35;
const MAX_SCALE = 4;

type Props = {
  art: Art;
  format: PreparationFormat;
  projectId?: string;
  onClose: () => void;
  onSaved: (item: PreparedItem) => void;
  onEnhanced?: (newArt: Art) => void;
};

function transformFrom(value: FrameTransform): FrameTransform {
  return {
    offset_x_norm: value.offset_x_norm,
    offset_y_norm: value.offset_y_norm,
    scale: value.scale,
    rotation_deg: value.rotation_deg,
  };
}

export function FrameEditorDialog({ art, format, projectId, onClose, onSaved, onEnhanced }: Props) {
  const [activeArt, setActiveArt] = useState<Art>(art);
  const [frame, setFrame] = useState<FrameTransform>(automaticFrame);
  const frameRef = useRef<FrameTransform>(automaticFrame);
  const savedPreviewRevision = useRef(0);
  const [savedFrame, setSavedFrame] = useState<FrameTransform>(automaticFrame);
  const [bleedFill, setBleedFill] = useState<BleedFillMode>("neutral");
  const [savedBleedFill, setSavedBleedFill] = useState<BleedFillMode>("neutral");
  const [sharpen, setSharpen] = useState(false);
  const [savedSharpen, setSavedSharpen] = useState(false);
  const [presets, setPresets] = useState<SmartCropPreset[]>([]);
  const [recommendUpscale, setRecommendUpscale] = useState(false);
  const [recommendedScale, setRecommendedScale] = useState<2 | 4 | null>(null);
  const [enhancing, setEnhancing] = useState(false);
  const [enhanceProgress, setEnhanceProgress] = useState(0);
  const [enhanceModel, setEnhanceModel] = useState<EnhanceModel>("auto");
  const [savedItem, setSavedItem] = useState<PreparedItem | null>(null);
  const [showGuides, setShowGuides] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    setActiveArt(art);
  }, [art]);

  function updateFrame(next: FrameTransform) {
    frameRef.current = next;
    setFrame(next);
    setSuccess("");
  }

  useEffect(() => {
    let active = true;
    setLoading(true);
    Promise.all([
      getFrame(activeArt.id, format.id, projectId),
      getSmartCrop(activeArt.id, format.id).catch(() => null),
    ])
      .then(([saved, smart]) => {
        if (!active) return;
        const next = transformFrom(saved);
        frameRef.current = next;
        setFrame(next);
        setSavedFrame(next);
        const nextBleed = saved.bleed_fill ?? "neutral";
        const nextSharpen = saved.sharpen ?? false;
        setBleedFill(nextBleed);
        setSavedBleedFill(nextBleed);
        setSharpen(nextSharpen);
        setSavedSharpen(nextSharpen);
        if (smart) {
          setPresets(smart.presets);
          setRecommendUpscale(smart.recommend_upscale);
          setRecommendedScale(smart.recommended_scale);
        }
      })
      .catch((reason: unknown) => { if (active) setError(reason instanceof Error ? reason.message : "Não foi possível carregar o enquadramento salvo."); })
      .finally(() => { if (active) setLoading(false); });
    const initialPreviewRevision = savedPreviewRevision.current;
    listPreparedItems({ art_id: activeArt.id, project_id: projectId }).then((items) => {
      if (!active || savedPreviewRevision.current !== initialPreviewRevision) return;
      const matching = items.filter((item) => item.format_id === format.id);
      const prepared = matching.find((item) => item.project_id === projectId)
        ?? matching.find((item) => item.project_id === null)
        ?? null;
      setSavedItem(prepared);
    }).catch(() => { if (active) setSavedItem(null); });
    return () => { active = false; };
  }, [activeArt.id, format.id, projectId]);

  async function save(reset = false) {
    const submittedFrame = reset ? automaticFrame : transformFrom(frameRef.current);
    const submittedBleed: BleedFillMode = reset ? "neutral" : bleedFill;
    const submittedSharpen = reset ? false : sharpen;
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      const result = await saveFrame({
        art_id: activeArt.id,
        format_id: format.id,
        project_id: projectId,
        ...submittedFrame,
        bleed_fill: submittedBleed,
        sharpen: submittedSharpen,
        reset,
      });
      const persisted = transformFrom(result.frame);
      frameRef.current = persisted;
      setFrame(persisted);
      setSavedFrame(persisted);
      const persistedBleed = result.frame.bleed_fill ?? "neutral";
      const persistedSharpen = result.frame.sharpen ?? false;
      setBleedFill(persistedBleed);
      setSavedBleedFill(persistedBleed);
      setSharpen(persistedSharpen);
      setSavedSharpen(persistedSharpen);
      savedPreviewRevision.current += 1;
      setSavedItem(result.item);
      setShowGuides(false);
      setSuccess("Enquadramento salvo e imagem regenerada.");
      onSaved(result.item);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível salvar o enquadramento.");
    } finally {
      setSaving(false);
    }
  }

  async function runAiEnhance(scale: 2 | 4) {
    setEnhancing(true);
    setEnhanceProgress(0);
    setError("");
    setSuccess("");
    try {
      const result = await enhanceArtWithProgress(
        activeArt.id,
        { scale, sharpen: true, replace_original: false, model: enhanceModel },
        setEnhanceProgress,
      );
      setActiveArt(result.art);
      onEnhanced?.(result.art);
      const modelLabel = result.model_used === "photo" ? "modelo foto" : result.model_used === "anime" ? "modelo anime" : "alta qualidade";
      setSuccess(`Imagem ampliada para ${result.new_width} × ${result.new_height} px (${result.engine === "realesrgan_onnx" ? `IA Real-ESRGAN, ${modelLabel}` : "Alta qualidade"}). Agora você pode salvar o enquadramento.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível melhorar a imagem.");
    } finally {
      setEnhancing(false);
      setEnhanceProgress(0);
    }
  }

  function applyPreset(preset: SmartCropPreset) {
    updateFrame(transformFrom(preset.frame));
    setBleedFill(preset.bleed_fill);
    if (preset.id === "fit_inside") setSharpen(true);
  }

  function rotateBy(degrees: number) {
    updateFrame({ ...frameRef.current, rotation_deg: Math.max(-180, Math.min(180, frameRef.current.rotation_deg + degrees)) });
  }

  function zoomBy(factor: number) {
    updateFrame({ ...frameRef.current, scale: Math.max(MIN_SCALE, Math.min(MAX_SCALE, frameRef.current.scale * factor)) });
  }

  const hasChanges = frame.offset_x_norm !== savedFrame.offset_x_norm
    || frame.offset_y_norm !== savedFrame.offset_y_norm
    || frame.scale !== savedFrame.scale
    || frame.rotation_deg !== savedFrame.rotation_deg
    || bleedFill !== savedBleedFill
    || sharpen !== savedSharpen;

  return <div className="fixed inset-0 z-[70] grid place-items-center bg-ink/40 p-3 sm:p-6" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !saving && !enhancing) onClose(); }}>
    <section role="dialog" aria-modal="true" aria-labelledby="frame-editor-title" className="my-3 flex max-h-[94vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-2xl">
      <header className="flex items-start justify-between border-b border-line px-5 py-4 sm:px-6"><div className="min-w-0"><p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">Editor de enquadramento</p><h2 id="frame-editor-title" className="mt-1 truncate text-base font-semibold text-ink">{activeArt.original_name}</h2><p className="mt-1 text-xs text-slate-500">{format.name} · {format.dpi} DPI · Origem {activeArt.width} × {activeArt.height} px</p></div><button type="button" onClick={onClose} disabled={saving || enhancing} aria-label="Fechar editor" className="rounded-md px-2 py-1 text-slate-400 hover:bg-slate-50 disabled:opacity-50">×</button></header>
      <div className="overflow-y-auto p-4 sm:p-6"><div className="mx-auto max-w-[560px]"><FrameCanvas art={activeArt} format={format} frame={frame} bleedFill={bleedFill} onChange={updateFrame} disabled={loading || saving || enhancing}/><p className="mt-2 text-center text-[11px] text-slate-400">Arraste a imagem; use a roda do mouse sobre a prévia para ajustar o zoom.</p><div className="mt-3 flex flex-wrap justify-center gap-x-4 gap-y-1 text-[10px] text-slate-500"><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-red-500"/>Corte/sangria</span><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-amber-500"/>Área final</span><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-green-600"/>Área segura</span></div></div>
        {presets.length > 0 && <div className="mx-auto mt-5 max-w-2xl rounded-xl border border-line bg-[#f9faf9] p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-[11px] font-semibold text-ink">Recortes inteligentes</p>
            <div className="flex flex-wrap gap-1.5">
              <button type="button" disabled={loading || saving || enhancing} onClick={() => void runAiEnhance(2)} className="rounded-md border border-line bg-white px-2.5 py-1 text-[10px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">{enhancing ? `Melhorando… ${enhanceProgress}%` : "Melhorar IA 2×"}</button>
              <button type="button" disabled={loading || saving || enhancing} onClick={() => void runAiEnhance(4)} className="rounded-md border border-line bg-white px-2.5 py-1 text-[10px] font-medium text-accent hover:bg-[#eef4f1] disabled:opacity-40">{enhancing ? "Melhorando…" : "IA 4×"}</button>
            </div>
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
            <label className="text-[10px] font-medium text-slate-600" htmlFor="enhance-model">Modelo de IA</label>
            <select id="enhance-model" value={enhanceModel} disabled={enhancing} onChange={(event) => setEnhanceModel(event.target.value as EnhanceModel)} className="rounded-md border border-line bg-white px-2 py-1 text-[10px] text-ink disabled:opacity-40">
              <option value="auto">Automático (detecta o tipo)</option>
              <option value="anime">Anime / ilustração</option>
              <option value="photo">Foto</option>
            </select>
            {enhanceModel !== "photo" && <span className="text-[10px] text-amber-800">O modelo anime pode plastificar foto; para fotografia, escolha Foto.</span>}
          </div>
          {enhancing && <div className="mt-2.5" role="status" aria-label={`Melhorando imagem: ${enhanceProgress}%`}><div className="h-1.5 overflow-hidden rounded-full bg-slate-200"><div className="h-full rounded-full bg-accent transition-all" style={{ width: `${enhanceProgress}%` }}/></div><p className="mt-1 text-[10px] text-slate-500">Melhorando em segundo plano… {enhanceProgress}%</p></div>}
          <div className="mt-2.5 grid gap-2 sm:grid-cols-3">{presets.map((preset) => <button key={preset.id} type="button" disabled={loading || saving || enhancing} onClick={() => applyPreset(preset)} title={preset.description} className="rounded-lg border border-line bg-white px-3 py-2 text-left hover:border-accent hover:bg-[#eef4f1] disabled:opacity-40"><span className="block text-[11px] font-semibold text-ink">{preset.label}</span><span className="mt-0.5 block text-[10px] leading-4 text-slate-500">{preset.description}</span></button>)}</div>
          {recommendUpscale && recommendedScale && <p className="mt-2.5 rounded-md bg-amber-50 px-3 py-2 text-[11px] text-amber-900">Esta imagem tem resolução baixa para {format.dpi} DPI. Recomendamos clicar em <strong>Melhorar IA {recommendedScale}×</strong> acima para evitar serrilhado na impressão.</p>}
        </div>}
        <div className="mx-auto mt-5 grid max-w-2xl gap-5 sm:grid-cols-2">
          <div><label htmlFor="frame-scale" className="block text-xs font-medium text-slate-600">Zoom <span className="ml-1 rounded bg-[#f3f6f3] px-1.5 py-0.5 text-accent">{frame.scale.toFixed(2)}×</span></label><div className="mt-2 flex items-center gap-2"><button type="button" aria-label="Diminuir zoom" disabled={loading || saving || enhancing} onClick={() => zoomBy(0.9)} className="h-8 w-8 rounded-md border border-line text-base text-slate-600 hover:bg-slate-50 disabled:opacity-40">−</button><input id="frame-scale" type="range" min={MIN_SCALE} max={MAX_SCALE} step="0.01" value={frame.scale} disabled={loading || saving || enhancing} onChange={(event) => updateFrame({ ...frameRef.current, scale: Number(event.target.value) })} className="block min-w-0 flex-1 accent-[#1f6b58] disabled:opacity-40"/><button type="button" aria-label="Aumentar zoom" disabled={loading || saving || enhancing} onClick={() => zoomBy(1.1)} className="h-8 w-8 rounded-md border border-line text-base text-slate-600 hover:bg-slate-50 disabled:opacity-40">+</button></div><span className="mt-1 flex justify-between text-[10px] font-normal text-slate-400"><span>Afastar {MIN_SCALE}×</span><span>Aproximar {MAX_SCALE}×</span></span></div>
          <div><label htmlFor="frame-rotation" className="block text-xs font-medium text-slate-600">Rotação <span className="ml-1 rounded bg-[#f3f6f3] px-1.5 py-0.5 text-accent">{Math.round(frame.rotation_deg)}°</span></label><input id="frame-rotation" type="range" min="-180" max="180" step="1" value={frame.rotation_deg} disabled={loading || saving || enhancing} onChange={(event) => updateFrame({ ...frameRef.current, rotation_deg: Number(event.target.value) })} className="mt-3 block w-full accent-[#1f6b58] disabled:opacity-40"/><div className="mt-2 flex gap-2"><button type="button" disabled={loading || saving || enhancing} onClick={() => rotateBy(-90)} className="rounded-md border border-line px-2.5 py-1.5 text-[10px] text-slate-600 hover:bg-slate-50 disabled:opacity-40">−90°</button><button type="button" disabled={loading || saving || enhancing} onClick={() => rotateBy(90)} className="rounded-md border border-line px-2.5 py-1.5 text-[10px] text-slate-600 hover:bg-slate-50 disabled:opacity-40">+90°</button><button type="button" disabled={loading || saving || enhancing} onClick={() => updateFrame({ ...frameRef.current, rotation_deg: 0 })} className="rounded-md border border-line px-2.5 py-1.5 text-[10px] text-slate-600 hover:bg-slate-50 disabled:opacity-40">Zerar rotação</button></div></div>
        </div>
        <div className="mx-auto mt-4 flex max-w-2xl flex-wrap gap-4 rounded-lg border border-line px-3.5 py-2.5">
          <label className="flex cursor-pointer items-center gap-2 text-xs text-ink"><input type="checkbox" checked={bleedFill === "edge_extend"} onChange={(event) => { setBleedFill(event.target.checked ? "edge_extend" : "neutral"); setSuccess(""); }} disabled={loading || saving || enhancing} className="accent-[#1f6b58]"/>Estender imagem na sangria (sem borda cinza)</label>
          <label className="flex cursor-pointer items-center gap-2 text-xs text-ink"><input type="checkbox" checked={sharpen} onChange={(event) => { setSharpen(event.target.checked); setSuccess(""); }} disabled={loading || saving || enhancing} className="accent-[#1f6b58]"/>Aplicar nitidez para impressão</label>
        </div>
        {hasChanges && <p role="status" className="mx-auto mt-5 max-w-2xl rounded-lg bg-amber-50 px-3 py-2.5 text-xs text-amber-900">Há alterações de enquadramento ainda não salvas.</p>}
        <div className="mx-auto mt-3 max-w-2xl rounded-lg border border-line bg-slate-50 px-3 py-2.5 text-[10px] leading-5 text-slate-600"><p><span className="font-semibold text-ink">Valores salvos:</span> pan X {savedFrame.offset_x_norm.toFixed(3)} · pan Y {savedFrame.offset_y_norm.toFixed(3)} · zoom {savedFrame.scale.toFixed(2)}× · rotação {savedFrame.rotation_deg.toFixed(1)}°</p><p><span className="font-semibold text-ink">Valores atuais:</span> pan X {frame.offset_x_norm.toFixed(3)} · pan Y {frame.offset_y_norm.toFixed(3)} · zoom {frame.scale.toFixed(2)}× · rotação {frame.rotation_deg.toFixed(1)}°</p></div>
        {error && <p role="alert" className="mx-auto mt-3 max-w-2xl rounded-lg bg-rose-50 px-3 py-2.5 text-xs text-rose-700">{error}</p>}
        {success && <p role="status" className="mx-auto mt-3 max-w-2xl rounded-lg bg-emerald-50 px-3 py-2.5 text-xs text-emerald-800">{success}</p>}
        {savedItem && <section className="mx-auto mt-4 max-w-2xl overflow-hidden rounded-lg border border-line"><div className="flex items-center justify-between gap-3 border-b border-line px-3 py-2"><div><h3 className="text-[11px] font-semibold text-ink">Imagem regenerada</h3><p className="text-[10px] text-slate-500">{savedItem.cut_area.width_px} × {savedItem.cut_area.height_px} px · {savedItem.dpi} DPI{savedItem.original_effective_dpi != null && <> · detalhe real ≈ {Math.round(savedItem.original_effective_dpi)} DPI{(savedItem.ai_upscale_factor ?? 1) > 1 && savedItem.ai_effective_dpi != null && <> · após IA ≈ {Math.round(savedItem.ai_effective_dpi)} DPI (pixel gerado)</>}</>}</p></div><div className="flex gap-1"><button type="button" onClick={() => setShowGuides(false)} aria-pressed={!showGuides} className={`rounded px-2 py-1 text-[10px] ${!showGuides ? "bg-[#eef4f1] text-accent" : "text-slate-500"}`}>Arte</button><button type="button" onClick={() => setShowGuides(true)} aria-pressed={showGuides} className={`rounded px-2 py-1 text-[10px] ${showGuides ? "bg-[#eef4f1] text-accent" : "text-slate-500"}`}>Guias</button></div></div><img src={preparedAssetUrl(showGuides ? savedItem.guides_url : savedItem.image_url)} alt={showGuides ? "Imagem regenerada com guias" : "Imagem regenerada"} className="mx-auto max-h-48 w-full bg-[#fafaf8] object-contain p-2"/>{savedItem.has_exposed_area && <p className="bg-amber-50 px-3 py-2 text-[10px] text-amber-900">{savedItem.coverage_warning}</p>}</section>}
      </div>
      <footer className="flex flex-col-reverse gap-2 border-t border-line px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-6"><button type="button" onClick={() => void save(true)} disabled={loading || saving || enhancing} className="w-fit rounded-lg px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-40">Resetar enquadramento</button><div className="flex justify-end gap-2"><button type="button" onClick={onClose} disabled={saving || enhancing} className="rounded-lg border border-line px-4 py-2.5 text-xs font-medium text-slate-600 disabled:opacity-50">Fechar</button><button type="button" onClick={() => void save()} disabled={loading || saving || enhancing} className="rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-50">{loading ? "Carregando…" : saving ? "Salvando e preparando…" : "Salvar enquadramento"}</button></div></footer>
    </section>
  </div>;
}
