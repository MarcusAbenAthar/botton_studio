"use client";

import { useEffect, useState, type ReactNode } from "react";
import { createExport, exportDownloadUrl, listExports, listPrintSheets } from "@/lib/api";
import type { ExportRecord, Mockup, PreparedItem, PrintSheet } from "@/types/api";

type Props = { projectId: string; sheets: PrintSheet[]; prepared: PreparedItem[]; mockups: Mockup[] };

export function ExportPackagePanel({ projectId, sheets, prepared, mockups }: Props) {
  const [history, setHistory] = useState<ExportRecord[]>([]);
  const [includeSheets, setIncludeSheets] = useState(true);
  const [includePrepared, setIncludePrepared] = useState(true);
  const [includeMockups, setIncludeMockups] = useState(false);
  const [selectedSheets, setSelectedSheets] = useState<string[]>([]);
  const [selectedPrepared, setSelectedPrepared] = useState<string[]>([]);
  const [selectedMockups, setSelectedMockups] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    listExports(projectId)
      .then(setHistory)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "Não foi possível carregar os arquivos do projeto."));
  }, [projectId]);

  useEffect(() => {
    const valid = new Set(sheets.map((item) => item.id));
    setSelectedSheets((current) => current.filter((id) => valid.has(id)));
  }, [sheets]);

  useEffect(() => {
    const valid = new Set(prepared.map((item) => item.id));
    setSelectedPrepared((current) => current.filter((id) => valid.has(id)));
  }, [prepared]);

  useEffect(() => {
    const valid = new Set(mockups.map((item) => item.id));
    setSelectedMockups((current) => current.filter((id) => valid.has(id)));
  }, [mockups]);

  function toggle(setter: (update: (current: string[]) => string[]) => void, id: string, checked: boolean) {
    setter((current) => (checked ? (current.includes(id) ? current : [...current, id]) : current.filter((value) => value !== id)));
  }

  function handleEnable(
    checked: boolean,
    setEnabled: (value: boolean) => void,
    selected: string[],
    setSelected: (ids: string[]) => void,
    allIds: string[],
  ) {
    setEnabled(checked);
    if (checked && selected.length === 0 && allIds.length > 0) {
      setSelected(allIds);
    }
  }

  const totalSelected =
    (includeSheets ? selectedSheets.length : 0) +
    (includePrepared ? selectedPrepared.length : 0) +
    (includeMockups ? selectedMockups.length : 0);

  async function generate() {
    if (totalSelected === 0) {
      setError("Selecione ao menos uma cartela, preparação ou mockup para exportar.");
      return;
    }
    setBusy(true); setError(""); setNotice("");
    try {
      const record = await createExport({
        project_id: projectId,
        include_sheets: includeSheets,
        include_prepared: includePrepared,
        include_mockups: includeMockups,
        sheet_ids: includeSheets ? selectedSheets : [],
        prepared_ids: includePrepared ? selectedPrepared : [],
        mockup_ids: includeMockups ? selectedMockups : [],
      });
      setHistory((current) => [record, ...current]);
      setNotice("Pacote ZIP criado. O download começará agora.");
      window.location.assign(exportDownloadUrl(record.download_url));
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível criar o pacote ZIP."); }
    finally { setBusy(false); }
  }

  return <section className="mt-9 rounded-xl border border-line bg-white p-5 sm:p-6">
    <div className="mb-5"><h2 className="text-sm font-semibold text-ink">Exportar pacote ZIP</h2><p className="mt-1 text-xs text-slate-500">Escolha exatamente quais cartelas, preparações e mockups deste projeto deseja incluir.</p></div>
    {error && <p role="alert" className="mb-4 rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}{notice && <p role="status" className="mb-4 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{notice}</p>}
    <div className="space-y-4">
      <ExportCategory
        title="Cartelas A4/A5"
        enabled={includeSheets}
        onEnabled={(checked) => handleEnable(checked, setIncludeSheets, selectedSheets, setSelectedSheets, sheets.map((s) => s.id))}
        onToggleAll={() => setSelectedSheets(selectedSheets.length === sheets.length ? [] : sheets.map((s) => s.id))}
        selectedCount={selectedSheets.length}
        empty="Nenhuma cartela gerada para este projeto."
        count={sheets.length}
      >
        {sheets.map((sheet) => <Choice key={sheet.id} checked={selectedSheets.includes(sheet.id)} onChange={(checked) => toggle(setSelectedSheets, sheet.id, checked)} label={`${sheet.paper_size} · ${sheet.orientation === "portrait" ? "Retrato" : "Paisagem"} · ${sheet.total_pages} folha(s) · ${sheet.total_pieces} peças`}/>) }
      </ExportCategory>
      <ExportCategory
        title="Preparações"
        enabled={includePrepared}
        onEnabled={(checked) => handleEnable(checked, setIncludePrepared, selectedPrepared, setSelectedPrepared, prepared.map((p) => p.id))}
        onToggleAll={() => setSelectedPrepared(selectedPrepared.length === prepared.length ? [] : prepared.map((p) => p.id))}
        selectedCount={selectedPrepared.length}
        empty="Nenhuma preparação disponível."
        count={prepared.length}
      >
        {prepared.map((item) => <Choice key={item.id} checked={selectedPrepared.includes(item.id)} onChange={(checked) => toggle(setSelectedPrepared, item.id, checked)} label={`${item.art_name} · ${item.format_name} · ${item.dpi} DPI`}/>) }
      </ExportCategory>
      <ExportCategory
        title="Mockups"
        enabled={includeMockups}
        onEnabled={(checked) => handleEnable(checked, setIncludeMockups, selectedMockups, setSelectedMockups, mockups.map((m) => m.id))}
        onToggleAll={() => setSelectedMockups(selectedMockups.length === mockups.length ? [] : mockups.map((m) => m.id))}
        selectedCount={selectedMockups.length}
        empty="Nenhum mockup gerado para este projeto."
        count={mockups.length}
      >
        {mockups.map((item) => <Choice key={item.id} checked={selectedMockups.includes(item.id)} onChange={(checked) => toggle(setSelectedMockups, item.id, checked)} label={`${item.art_name} · ${item.format_name} · ${item.style}`}/>) }
      </ExportCategory>
    </div>
    <button type="button" disabled={busy || totalSelected === 0} onClick={() => void generate()} className="mt-5 rounded-lg bg-ink px-4 py-2.5 text-xs font-medium text-white hover:bg-[#293a35] disabled:opacity-40">{busy ? "Montando pacote…" : `Gerar e baixar ZIP (${totalSelected})`}</button>
    <div className="mt-7 border-t border-line pt-5"><h3 className="text-xs font-semibold text-ink">Histórico de pacotes</h3>{history.length ? <ul className="mt-3 divide-y divide-line">{history.map((item) => <li key={item.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between"><div><p className="text-xs font-medium text-ink">{item.filename}</p><p className="mt-1 text-[10px] text-slate-500">Exportado em {item.created_at} · {item.included_sheets} cartelas · {item.included_prepared} preparações · {item.included_mockups} mockups</p></div><a href={exportDownloadUrl(item.download_url)} className="w-fit rounded-md border border-line px-3 py-2 text-[10px] font-medium text-accent hover:bg-slate-50">Baixar ZIP</a></li>)}</ul> : <p className="mt-2 text-[11px] text-slate-500">Nenhum pacote exportado para este projeto.</p>}</div>
  </section>;
}

function ExportCategory(props: { title: string; enabled: boolean; onEnabled: (value: boolean) => void; onToggleAll: () => void; selectedCount: number; empty: string; count: number; children: ReactNode }) {
  const { title, enabled, onEnabled, onToggleAll, selectedCount, empty, count, children } = props;
  return <fieldset className="rounded-lg border border-line p-3"><div className="flex flex-wrap items-center justify-between gap-2"><label className="flex cursor-pointer items-center gap-2 text-xs font-medium text-ink"><input type="checkbox" checked={enabled} onChange={(event) => onEnabled(event.target.checked)} className="accent-[#1f6b58]"/>{title}<span className="text-[10px] font-normal text-slate-400">({enabled ? `${selectedCount}/${count}` : count})</span></label>{enabled && count > 0 && <button type="button" onClick={onToggleAll} className="text-[11px] font-medium text-accent hover:underline">{selectedCount === count ? "Limpar seleção" : "Selecionar todas"}</button>}</div>{enabled && <div className="mt-3 flex max-h-40 flex-wrap gap-2 overflow-auto">{count ? children : <p className="text-[11px] text-slate-400">{empty}</p>}</div>}</fieldset>;
}

function Choice(props: { checked: boolean; onChange: (checked: boolean) => void; label: string }) {
  return <label className="flex max-w-full cursor-pointer items-center gap-2 rounded-md bg-slate-50 px-2.5 py-2 text-[10px] text-slate-600"><input type="checkbox" checked={props.checked} onChange={(event) => props.onChange(event.target.checked)} className="accent-[#1f6b58]"/><span className="truncate">{props.label}</span></label>;
}
