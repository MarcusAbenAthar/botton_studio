export type HealthResponse = {
  status: "ok";
  service: string;
  version: string;
};

export type ProjectFormat = "button_44mm" | "square_50mm";

export type Project = {
  id: string;
  name: string;
  description: string | null;
  default_format: ProjectFormat;
  created_at: string;
  updated_at: string;
};

export type ArtFormat = "PNG" | "JPEG" | "WEBP";

export type Art = {
  id: string;
  original_name: string;
  filename: string;
  thumbnail_filename: string;
  width: number;
  height: number;
  size_bytes: number;
  uploaded_at: string;
  project_ids: string[];
  format: ArtFormat;
  source_url?: string | null;
  source?: string | null;
};

export type SearchSourceMode = "all" | "open" | "api";
export type SearchProvider = "wallhaven" | "openverse" | "wikimedia" | "pexels" | "pixabay" | "unsplash" | "pinterest";

export type ImageCandidate = {
  id: string;
  title: string;
  preview_url: string;
  image_url: string;
  width: number;
  height: number;
  source: string;
};

export type ImageDownloadResponse = {
  succeeded: number;
  failed: number;
  results: { url: string; success: boolean; art: Art | null; error: string | null }[];
};

export type ProjectDetail = Project & { arts: Art[] };

export type FormatShape = "circular" | "rectangular";

export type PreparationFormat = {
  id: string;
  name: string;
  shape: FormatShape;
  width_mm: number;
  height_mm: number | null;
  bleed_mm: number;
  safe_margin_mm: number;
  dpi: number;
  is_default: boolean;
  created_at: string;
  updated_at: string;
};

export type Dimensions = {
  width_mm: number;
  height_mm: number;
  width_px: number;
  height_px: number;
};

export type BleedFillMode = "neutral" | "edge_extend";

export type EnhanceModel = "auto" | "anime" | "photo";

export type ArtEnhanceResult = {
  art: Art;
  engine: "realesrgan_onnx" | "pillow_hq";
  model_used?: "anime" | "photo" | null;
  scale: number;
  previous_width: number;
  previous_height: number;
  new_width: number;
  new_height: number;
};

export type SmartCropPreset = {
  id: "best" | "portrait" | "fit_inside";
  label: string;
  description: string;
  frame: FrameTransform;
  bleed_fill: BleedFillMode;
};

export type SmartCropResponse = {
  art_id: string;
  format_id: string;
  presets: SmartCropPreset[];
  recommend_upscale: boolean;
  recommended_scale: 2 | 4 | null;
  original_effective_dpi?: number | null;
  face_detected?: boolean;
};

export type EnhanceJob = {
  id: string;
  art_id: string;
  status: "queued" | "running" | "done" | "error";
  progress: number;
  tiles_done: number;
  tiles_total: number;
  result: ArtEnhanceResult | null;
  error: string | null;
};

export type PreparedItem = {
  id: string;
  art_id: string;
  art_name: string;
  project_id: string | null;
  format_id: string;
  format_name: string;
  shape: FormatShape;
  dpi: number;
  effective_dpi: number;
  original_effective_dpi?: number | null;
  ai_effective_dpi?: number | null;
  ai_upscale_factor?: number;
  frame: FrameTransform;
  safe_area: Dimensions;
  final_area: Dimensions;
  cut_area: Dimensions;
  image_filename: string;
  guides_filename: string;
  image_url: string;
  guides_url: string;
  low_resolution: boolean;
  warning: string | null;
  has_exposed_area: boolean;
  coverage_warning: string | null;
  bleed_fill?: BleedFillMode;
  sharpen?: boolean;
  created_at: string;
};

export type FrameTransform = {
  offset_x_norm: number;
  offset_y_norm: number;
  scale: number;
  rotation_deg: number;
};

export type FrameState = FrameTransform & {
  art_id: string;
  format_id: string;
  project_id: string | null;
  bleed_fill?: BleedFillMode;
  sharpen?: boolean;
  updated_at: string;
};

export type FrameSaveResult = { frame: FrameState; item: PreparedItem };

export type MockupStyle = "studio_pin_duo" | "studio_single" | "matte_soft";
export type SavedMockupStyle = MockupStyle | "studio_clean";

export type Mockup = {
  id: string;
  art_id: string;
  art_name: string;
  format_id: string;
  format_name: string;
  project_id: string | null;
  style: SavedMockupStyle;
  shape: FormatShape;
  width_mm: number;
  height_mm: number;
  width_px: number;
  height_px: number;
  canvas_width_px: number;
  canvas_height_px: number;
  image_filename: string;
  image_url: string;
  created_at: string;
};

export type SheetPage = {
  page_number: number;
  filename: string;
  image_url: string;
  width_mm: number;
  height_mm: number;
  width_px: number;
  height_px: number;
  piece_count: number;
};

export type PrintSheet = {
  id: string;
  project_id: string | null;
  paper_size: "A4" | "A5";
  orientation: "portrait" | "landscape";
  fill_mode: "manual" | "auto_fill";
  dpi: number;
  margin_mm: number;
  gap_mm: number;
  show_cut_guides: boolean;
  auto_rotate_fit: boolean;
  capacity_per_page: number;
  total_pieces: number;
  total_pages: number;
  pages: SheetPage[];
  created_at: string;
};

export type ExportRecord = {
  id: string;
  project_id: string | null;
  project_name: string | null;
  filename: string;
  download_url: string;
  included_sheets: number;
  included_prepared: number;
  included_mockups: number;
  files: string[];
  created_at: string;
};

export type FormatInput = {
  name: string;
  shape: FormatShape;
  width_mm: number;
  height_mm?: number;
  bleed_mm: number;
  safe_margin_mm: number;
  dpi: number;
};
