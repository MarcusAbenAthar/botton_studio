"use client";

import { useEffect, useState, useMemo } from "react";
import { downloadAsset, generatePrintSheet, listPrintSheets, sheetImageUrl } from "@/lib/api";
import type { PreparedItem, PrintSheet } from "@/types/api";

type Props = {
  projectId: string;
  prepared: PreparedItem[];
  sheets?: PrintSheet[];
  onSheetCreated?: (sheet: PrintSheet) => void;
};

export type SheetFormat = "circular" | "rectangular";

export function PrintSheetPanel({ projectId, prepared, sheets: externalSheets, onSheetCreated }: Props) {
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [format, setFormat] = useState<SheetFormat>("circular");
  const [paper, setPaper] = useState<"A4" | "A5">("A4");
  const [internalSheets, setInternalSheets] = useState<PrintSheet[]>([]);
  const sheets = externalSheets ?? internalSheets;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const availableByFormat = useMemo(
    () => prepared.filter((item) => item.shape === format),
    [prepared, format]
  );

  // Limpa a seleção ao trocar de formato, para não manter itens de um formato
  // que não são mais exibidos (ex.: voltar de quadrado para circular).
  useEffect(() => {
    setSelectedIds([]);
  }, [format]);

  useEffect(() => {
    if (externalSheets !== undefined) return;
    listPrintSheets(projectId)
      .then(setInternalSheets)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Não foi possível carregar as cartelas."));
  }, [projectId, externalSheets]);

  function toggle(id: string) {
    setSelectedIds((current) => (current.includes(id) ? current.filter((value) => value !== id) : [...current, id]));
  }

  async function generate() {
    if (!selectedIds.length) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await generatePrintSheet({
        project_id: projectId,
        items: selectedIds.map((preparedId) => ({ prepared_id: preparedId })),
        paper_size: paper,
      });
      if (onSheetCreated) onSheetCreated(created);
      else setInternalSheets((current) => [created, ...current]);
      setNotice(`Cartela criada: ${created.total_pieces} peça(s) em ${created.total_pages} folha(s).`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Não foi possível gerar a cartela.");
    } finally {
      setBusy(false);
    }
  }

  const formatLabel = format === "circular" ? "Botton circular" : "Quadrado";

  return (
    <section className="mt-9 rounded-xl border border-line bg-white p-5 sm:p-6">
      <div className="mb-5">
        <h2 className="text-sm font-semibold text-ink">Cartela de impressão</h2>
        <p className="mt-1 text-xs text-slate-500">
          Selecione as preparações, o formato e o tamanho da folha. A disposição, a sangria e o espaçamento são calculados automaticamente.
        </p>
      </div>
      {error && <p role="alert" className="mb-4 rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
      {notice && <p role="status" className="mb-4 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{notice}</p>}

      {availableByFormat.length ? (
        <>
          <div className="mb-4 grid gap-2 sm:grid-cols-3 items-end">
            <label className="flex items-center gap-2 rounded-lg border border-line p-3">
              <span className="text-[11px] text-slate-600">Formato</span>
              <select value={format} onChange={(e) => setFormat(e.target.value as SheetFormat)} className="mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 text-xs">
                <option value="circular">Botton circular</option>
                <option value="rectangular">Quadrado</option>
              </select>
            </label>
            <label className="flex items-center gap-2 rounded-lg border border-line p-3">
              <span className="text-[11px] text-slate-600">Papel</span>
              <select value={paper} onChange={(e) => setPaper(e.target.value as "A4" | "A5")} className="mt-1 w-full rounded-lg border border-line bg-white px-3 py-2 text-xs">
                <option value="A4">A4 · 210 × 297 mm</option>
                <option value="A5">A5 · 148 × 210 mm</option>
              </select>
            </label>
            <button type="button" disabled={!selectedIds.length || busy} onClick={() => void generate()} className="rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-40">
              {busy ? "Gerando cartela…" : "Gerar cartela"}
            </button>
          </div>

          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {availableByFormat.map((item) => {
              const selected = selectedIds.includes(item.id);
              return (
                <label key={item.id} className={`flex items-center gap-3 rounded-lg border p-3 ${selected ? "border-ink bg-[#eef4f1]" : "border-line"}`}>
                  <input type="checkbox" checked={selected} onChange={() => toggle(item.id)} className="accent-[#1f6b58]" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-medium text-ink">{item.art_name}</span>
                    <span className="block text-[10px] text-slate-500">
                      {item.format_name} · corte {item.cut_area.width_mm} × {item.cut_area.height_mm} mm
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        </>
      ) : (
        <div className="rounded-lg border border-dashed border-line px-5 py-8 text-center">
          <p className="text-xs font-medium text-ink">Ainda não há artes preparadas neste formato.</p>
          <p className="mt-1 text-[11px] text-slate-500">
            Prepare pelo menos uma arte no formato {formatLabel} para montar uma cartela.
          </p>
        </div>
      )}
      {sheets.length > 0 && (
        <div className="mt-7 space-y-6 border-t border-line pt-5">
          {sheets.map((sheet) => (
            <article key={sheet.id}>
              <div className="mb-3 flex flex-wrap justify-between gap-2">
                <div>
                  <h3 className="text-xs font-semibold text-ink">{sheet.paper_size}</h3>
                  <p className="mt-1 text-[10px] text-slate-500">
                    {sheet.total_pieces} peça(s) · {sheet.total_pages} folha(s) · capacidade de {sheet.capacity_per_page}/folha
                  </p>
                </div>
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                {sheet.pages.map((page) => (
                  <figure key={page.filename} className="overflow-hidden rounded-lg border border-line">
                    <div className="bg-slate-100 p-2">
                      <a href={sheetImageUrl(page.image_url)} target="_blank" rel="noreferrer">
                        <img src={sheetImageUrl(page.image_url)} alt={`Cartela ${sheet.paper_size}, folha ${page.page_number}`} className="mx-auto max-h-[520px] w-full object-contain" />
                      </a>
                    </div>
                    <figcaption className="flex items-center justify-between gap-2 px-3 py-2 text-[10px] text-slate-500">
                      <span>Folha {page.page_number}: {page.piece_count} peça(s) · {page.width_mm} × {page.height_mm} mm</span>
                      <button type="button" onClick={() => void downloadAsset(sheetImageUrl(page.image_url), page.filename)} className="shrink-0 font-medium text-accent hover:underline">Baixar PNG</button>
                    </figcaption>
                  </figure>
                ))}
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
