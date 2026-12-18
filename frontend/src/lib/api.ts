import type { Art, ArtEnhanceResult, EnhanceJob, EnhanceModel, BleedFillMode, ExportRecord, FormatInput, FrameSaveResult, FrameState, FrameTransform, HealthResponse, ImageCandidate, ImageDownloadResponse, Mockup, MockupStyle, PreparationFormat, PreparedItem, PrintSheet, Project, ProjectDetail, ProjectFormat, SearchProvider, SearchSourceMode, SmartCropResponse } from "@/types/api";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, { ...init, cache: "no-store" });
  if (!response.ok) {
    let message = "Não foi possível concluir a solicitação.";
    try {
      const body = (await response.json()) as { detail?: string | unknown[]; message?: string };
      message = typeof body.detail === "string" ? body.detail : body.message ?? message;
    } catch {
      // Mantém a mensagem padrão quando a resposta não é JSON.
    }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/api/health");
}

export function listProjects(): Promise<Project[]> {
  return request<Project[]>("/api/projects");
}

export function createProject(input: { name: string; description?: string; default_format: ProjectFormat }): Promise<Project> {
  return request<Project>("/api/projects", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function getProject(projectId: string): Promise<ProjectDetail> {
  return request<ProjectDetail>(`/api/projects/${encodeURIComponent(projectId)}`);
}

export function removeProject(projectId: string): Promise<void> {
  return request<void>(`/api/projects/${encodeURIComponent(projectId)}`, { method: "DELETE" });
}

export function listArts(search = ""): Promise<Art[]> {
  const query = search ? `?search=${encodeURIComponent(search)}` : "";
  return request<Art[]>(`/api/arts${query}`);
}

export function removeArt(artId: string): Promise<void> {
  return request<void>(`/api/arts/${encodeURIComponent(artId)}`, { method: "DELETE" });
}

export function removeArts(artIds: string[]): Promise<{ deleted: number }> {
  return request<{ deleted: number }>("/api/arts/batch-delete", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ art_ids: artIds }) });
}

export function removeAllArts(): Promise<{ deleted: number }> {
  return request<{ deleted: number }>("/api/arts", { method: "DELETE" });
}

export function removeAllProjects(): Promise<{ deleted: number }> {
  return request<{ deleted: number }>("/api/projects", { method: "DELETE" });
}

export function removeAllMockups(): Promise<{ deleted: number }> {
  return request<{ deleted: number }>("/api/mockups", { method: "DELETE" });
}

export function clearAll(): Promise<{ arts: number; projects: number; mockups: number }> {
  return request<{ arts: number; projects: number; mockups: number }>("/api/reset", { method: "DELETE" });
}

export function linkArts(projectId: string, artIds: string[]): Promise<Art[]> {
  const form = new FormData();
  for (const artId of artIds) form.append("art_ids", artId);
  return request<Art[]>(`/api/projects/${encodeURIComponent(projectId)}/arts`, { method: "POST", body: form });
}

export function unlinkArt(projectId: string, artId: string): Promise<void> {
  return request<void>(`/api/projects/${encodeURIComponent(projectId)}/arts/${encodeURIComponent(artId)}`, { method: "DELETE" });
}

export function uploadArts(files: File[], onProgress?: (progress: number) => void, projectId?: string): Promise<Art[]> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const file of files) form.append("files", file);
    const endpoint = projectId ? `/api/projects/${encodeURIComponent(projectId)}/arts` : "/api/arts/upload";
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE_URL}${endpoint}`);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onerror = () => reject(new Error("Não foi possível conectar à API."));
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as Art[]);
        } catch {
          reject(new Error("A API retornou uma resposta inválida."));
        }
        return;
      }
      try {
        const body = JSON.parse(xhr.responseText) as { detail?: string | unknown[]; message?: string };
        reject(new Error(typeof body.detail === "string" ? body.detail : body.message ?? "Não foi possível enviar as imagens."));
      } catch {
        reject(new Error("Não foi possível enviar as imagens."));
      }
    };
    xhr.send(form);
  });
}

export function thumbnailUrl(art: Art): string {
  return `${API_BASE_URL}/api/media/thumbnails/${encodeURIComponent(art.thumbnail_filename)}`;
}

export function originalUrl(art: Art): string {
  return `${API_BASE_URL}/api/media/originals/${encodeURIComponent(art.filename)}`;
}

export function searchImages(input: {
  query: string;
  limit: number;
  orientation?: "landscape" | "portrait" | "square";
  minimum_width?: number;
  source_mode?: SearchSourceMode;
  providers?: SearchProvider[];
}): Promise<{ query: string; limit: number; results: ImageCandidate[]; warnings: string[] }> {
  return request<{ query: string; limit: number; results: ImageCandidate[]; warnings: string[] }>("/api/media/search", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export async function downloadAsset(url: string, filename: string): Promise<void> {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw new Error("Não foi possível baixar o arquivo.");
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

export function downloadImages(input: { items: { url: string; title?: string }[]; project_id?: string }): Promise<ImageDownloadResponse> {
  return request<ImageDownloadResponse>("/api/media/download", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function listFormats(): Promise<PreparationFormat[]> {
  return request<PreparationFormat[]>("/api/preparation/formats");
}

export function createFormat(input: FormatInput): Promise<PreparationFormat> {
  return request<PreparationFormat>("/api/preparation/formats", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function updateFormat(formatId: string, input: Partial<FormatInput>): Promise<PreparationFormat> {
  return request<PreparationFormat>(`/api/preparation/formats/${encodeURIComponent(formatId)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function removeFormat(formatId: string): Promise<void> {
  return request<void>(`/api/preparation/formats/${encodeURIComponent(formatId)}`, { method: "DELETE" });
}

export function runPreparation(input: { art_ids: string[]; project_id?: string; format_id?: string; auto_enhance?: boolean }): Promise<PreparedItem[]> {
  return request<PreparedItem[]>("/api/preparation/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function listPreparedItems(filters: { project_id?: string; art_id?: string } = {}): Promise<PreparedItem[]> {
  const params = new URLSearchParams();
  if (filters.project_id) params.set("project_id", filters.project_id);
  if (filters.art_id) params.set("art_id", filters.art_id);
  const query = params.size ? `?${params.toString()}` : "";
  return request<PreparedItem[]>(`/api/preparation/items${query}`);
}

export function preparedAssetUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export function deletePreparedItem(preparedId: string): Promise<void> {
  return request<void>(`/api/preparation/items/${encodeURIComponent(preparedId)}`, { method: "DELETE" });
}

export function getFrame(artId: string, formatId: string, projectId?: string): Promise<FrameState> {
  const query = new URLSearchParams({ art_id: artId, format_id: formatId });
  if (projectId) query.set("project_id", projectId);
  return request<FrameState>(`/api/preparation/frame?${query.toString()}`);
}

export function saveFrame(input: FrameTransform & { art_id: string; format_id: string; project_id?: string; bleed_fill?: BleedFillMode; sharpen?: boolean; reset?: boolean }): Promise<FrameSaveResult> {
  return request<FrameSaveResult>("/api/preparation/frame", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function getSmartCrop(artId: string, formatId: string): Promise<SmartCropResponse> {
  const query = new URLSearchParams({ art_id: artId, format_id: formatId });
  return request<SmartCropResponse>(`/api/preparation/smart-crop?${query.toString()}`);
}

export function enhanceArt(artId: string, input: { scale: 2 | 4; sharpen?: boolean; replace_original?: boolean; model?: EnhanceModel }): Promise<ArtEnhanceResult> {
  return request<ArtEnhanceResult>(`/api/arts/${encodeURIComponent(artId)}/enhance`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

/** Upscale em segundo plano: cria o job e consulta o progresso por tiles
 * até concluir, sem travar a requisição (CPU pode levar minutos). */
export async function enhanceArtWithProgress(
  artId: string,
  input: { scale: 2 | 4; sharpen?: boolean; replace_original?: boolean; model?: EnhanceModel },
  onProgress?: (progress: number) => void,
): Promise<ArtEnhanceResult> {
  let job = await request<EnhanceJob>(`/api/arts/${encodeURIComponent(artId)}/enhance/jobs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  onProgress?.(job.progress);
  while (job.status === "queued" || job.status === "running") {
    await new Promise((resolve) => window.setTimeout(resolve, 800));
    job = await request<EnhanceJob>(`/api/arts/enhance/jobs/${encodeURIComponent(job.id)}`);
    onProgress?.(job.progress);
  }
  if (job.status === "error" || !job.result) {
    throw new Error(job.error ?? "Não foi possível melhorar a imagem.");
  }
  return job.result;
}

export function listMockups(filters: { project_id?: string; art_id?: string } = {}): Promise<Mockup[]> {
  const params = new URLSearchParams();
  if (filters.project_id) params.set("project_id", filters.project_id);
  if (filters.art_id) params.set("art_id", filters.art_id);
  const query = params.size ? `?${params.toString()}` : "";
  return request<Mockup[]>(`/api/mockups${query}`);
}

export function generateMockups(input: { art_ids: string[]; format_id?: string; project_id?: string; style?: MockupStyle }): Promise<Mockup[]> {
  return request<Mockup[]>("/api/mockups/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function deleteMockup(mockupId: string): Promise<void> {
  return request<void>(`/api/mockups/${encodeURIComponent(mockupId)}`, { method: "DELETE" });
}

export function mockupImageUrl(mockup: Mockup): string {
  return `${API_BASE_URL}${mockup.image_url}`;
}

export function generatePrintSheet(input: {
  items: { prepared_id: string }[];
  project_id: string;
  paper_size: "A4" | "A5";
}): Promise<PrintSheet> {
  return request<PrintSheet>("/api/sheets/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function listPrintSheets(projectId: string): Promise<PrintSheet[]> {
  return request<PrintSheet[]>(`/api/sheets?project_id=${encodeURIComponent(projectId)}`);
}

export function sheetImageUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export function createExport(input: {
  project_id: string;
  include_sheets: boolean;
  include_prepared: boolean;
  include_mockups: boolean;
  sheet_ids: string[];
  prepared_ids: string[];
  mockup_ids: string[];
}): Promise<ExportRecord> {
  return request<ExportRecord>("/api/exports", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input) });
}

export function listExports(projectId: string): Promise<ExportRecord[]> {
  return request<ExportRecord[]>(`/api/exports?project_id=${encodeURIComponent(projectId)}`);
}

export function exportDownloadUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}
