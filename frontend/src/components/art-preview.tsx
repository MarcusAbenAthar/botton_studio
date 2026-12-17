import { originalUrl, thumbnailUrl } from "@/lib/api";
import type { Art } from "@/types/api";

export function ArtPreview({ art, children }: { art: Art; children?: React.ReactNode }) {
  return <article className="overflow-hidden rounded-xl border border-line bg-white">
    <a href={originalUrl(art)} target="_blank" rel="noreferrer" className="block aspect-square bg-[#f3f5f3]">
      <img src={thumbnailUrl(art)} alt={`Miniatura de ${art.original_name}`} className="h-full w-full object-contain" loading="lazy"/>
    </a>
    <div className="p-3.5"><p className="truncate text-xs font-medium text-ink" title={art.original_name}>{art.original_name}</p><p className="mt-1 text-[11px] text-slate-400">{art.width} × {art.height} px <span aria-hidden="true">·</span> {art.format}</p>{children}</div>
  </article>;
}
