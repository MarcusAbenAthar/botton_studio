"use client";

import { useState } from "react";
import { downloadAsset, mockupImageUrl } from "@/lib/api";
import type { Mockup } from "@/types/api";

function styleName(style: Mockup["style"]): string {
  if (style === "studio_pin_duo") return "Estúdio duplo (com verso)";
  if (style === "matte_soft") return "Fosco suave";
  return "Estúdio frontal";
}

type Props = { mockups: Mockup[]; loading?: boolean; onDelete?: (mockupId: string) => void };

export function MockupGallery({ mockups, loading = false, onDelete }: Props) {
  const [active, setActive] = useState<Mockup | null>(null);

  if (loading) return <p className="rounded-xl border border-line bg-white px-5 py-8 text-center text-xs text-slate-400">Carregando mockups…</p>;
  if (!mockups.length) return <div className="rounded-xl border border-dashed border-[#cfd8d2] bg-white px-6 py-10 text-center"><p className="text-sm font-medium text-ink">Nenhum mockup gerado</p><p className="mt-1 text-xs text-slate-500">Gere uma prévia para conferir a arte aplicada ao produto.</p></div>;

  return <>
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">{mockups.map((mockup) => <article key={mockup.id} className="overflow-hidden rounded-xl border border-line bg-white relative">
      <button type="button" onClick={() => setActive(mockup)} className="block w-full bg-[#f1f3f1] text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent" aria-label={`Ampliar mockup de ${mockup.art_name}`}>
        <img src={mockupImageUrl(mockup)} alt={`Mockup ${mockup.shape === "circular" ? "circular" : "retangular"} de ${mockup.art_name}`} className="aspect-[11/8.5] w-full object-contain" loading="lazy"/>
      </button>
      {onDelete && <button type="button" onClick={(event) => { event.stopPropagation(); onDelete(mockup.id); }} className="absolute top-2 right-2 p-1 text-slate-400 hover:text-rose-600" aria-label={`Remover mockup de ${mockup.art_name}`}>×</button>} <div className="flex items-start justify-between gap-3 p-3.5"><div className="min-w-0"><h3 className="truncate text-xs font-semibold text-ink">{mockup.art_name}</h3><p className="mt-1 text-[10px] text-slate-500">{mockup.format_name} · {mockup.width_mm} × {mockup.height_mm} mm</p></div><span className="shrink-0 rounded-full bg-[#eef4f1] px-2 py-1 text-[9px] font-medium text-accent">{styleName(mockup.style)}</span></div>
    </article>)}</div>
    {active && <div className="fixed inset-0 z-[80] grid place-items-center bg-ink/70 p-3 sm:p-8" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setActive(null); }}>
      <section role="dialog" aria-modal="true" aria-labelledby="mockup-viewer-title" className="flex max-h-[94vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white">
        <header className="flex items-center justify-between gap-4 border-b border-line px-4 py-3 sm:px-6"><div className="min-w-0"><h2 id="mockup-viewer-title" className="truncate text-sm font-semibold text-ink">{active.art_name}</h2><p className="mt-0.5 text-[11px] text-slate-500">{active.format_name} · {styleName(active.style)}</p></div><div className="flex items-center gap-2"><button type="button" onClick={() => void downloadAsset(mockupImageUrl(active), active.image_filename)} className="rounded-md border border-line px-3 py-1.5 text-xs font-medium text-accent hover:bg-slate-50">Baixar WEBP</button><button type="button" onClick={() => setActive(null)} aria-label="Fechar visualização" className="rounded-md px-2.5 py-1.5 text-lg text-slate-500 hover:bg-slate-100">×</button></div></header>
        <div className="min-h-0 flex-1 overflow-auto bg-[#f1f3f1] p-2 sm:p-5"><img src={mockupImageUrl(active)} alt={`Visualização ampliada do mockup de ${active.art_name}`} className="mx-auto max-h-[78vh] w-full object-contain"/></div>
      </section>
    </div>}
  </>;
}
