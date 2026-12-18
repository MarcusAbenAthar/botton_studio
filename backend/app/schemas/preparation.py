from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

FormatShape = Literal["circular", "rectangular"]
BleedFillMode = Literal["neutral", "edge_extend"]


class FormatInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    shape: FormatShape
    width_mm: float = Field(gt=0, le=1000)
    height_mm: float | None = Field(default=None, gt=0, le=1000)
    bleed_mm: float = Field(default=0, ge=0, le=100)
    safe_margin_mm: float = Field(default=0, ge=0, le=100)
    dpi: int = Field(default=300, ge=72, le=1200)

    @model_validator(mode="after")
    def validate_dimensions(self) -> "FormatInput":
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Informe um nome para o formato.")
        if self.shape == "circular":
            if self.height_mm is not None and self.height_mm != self.width_mm:
                raise ValueError("O formato circular precisa ter largura e altura iguais.")
            self.height_mm = self.width_mm
        elif self.height_mm is None:
            raise ValueError("Informe a altura do formato retangular.")
        if self.safe_margin_mm * 2 >= min(self.width_mm, self.height_mm or self.width_mm):
            raise ValueError("A área segura precisa ser menor que a metade de cada dimensão final.")
        return self


class FormatUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    shape: FormatShape | None = None
    width_mm: float | None = Field(default=None, gt=0, le=1000)
    height_mm: float | None = Field(default=None, gt=0, le=1000)
    bleed_mm: float | None = Field(default=None, ge=0, le=100)
    safe_margin_mm: float | None = Field(default=None, ge=0, le=100)
    dpi: int | None = Field(default=None, ge=72, le=1200)


class FormatRecord(FormatInput):
    id: str
    is_default: bool = False
    created_at: datetime
    updated_at: datetime


class Dimensions(BaseModel):
    width_mm: float
    height_mm: float
    width_px: int
    height_px: int


class PreparationRun(BaseModel):
    art_ids: list[str] = Field(min_length=1)
    format_id: str | None = None
    project_id: str | None = None
    bleed_fill: BleedFillMode | None = None
    sharpen: bool | None = None
    auto_enhance: bool = False
    enhance_model: Literal["auto", "anime", "photo"] = "auto"


class FrameTransform(BaseModel):
    offset_x_norm: float = Field(default=0, ge=-1, le=1)
    offset_y_norm: float = Field(default=0, ge=-1, le=1)
    scale: float = Field(default=1, ge=0.35, le=4)
    rotation_deg: float = Field(default=0, ge=-180, le=180)


class FrameState(FrameTransform):
    art_id: str
    format_id: str
    project_id: str | None = None
    bleed_fill: BleedFillMode = "neutral"
    sharpen: bool = False
    updated_at: datetime


class FrameUpdate(FrameTransform):
    art_id: str
    format_id: str
    project_id: str | None = None
    bleed_fill: BleedFillMode = "neutral"
    sharpen: bool = False
    reset: bool = False


class PreparedItem(BaseModel):
    id: str
    art_id: str
    art_name: str
    project_id: str | None = None
    format_id: str
    format_name: str
    shape: FormatShape
    dpi: int
    # DPI efetivo após eventual upscale com IA (compatibilidade).
    effective_dpi: float
    # DPI honesto: detalhe real da arte original x pixels gerados pela IA.
    # Pixel gerado não é detalhe real; low_resolution/warning usam o original.
    original_effective_dpi: float | None = None
    ai_effective_dpi: float | None = None
    ai_upscale_factor: int = 1
    frame: FrameTransform
    safe_area: Dimensions
    final_area: Dimensions
    cut_area: Dimensions
    image_filename: str
    guides_filename: str
    image_url: str
    guides_url: str
    low_resolution: bool
    warning: str | None = None
    has_exposed_area: bool = False
    coverage_warning: str | None = None
    bleed_fill: BleedFillMode = "neutral"
    sharpen: bool = False
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def support_older_preparations(cls, value: object) -> object:
        if isinstance(value, dict):
            value = dict(value)
            value.setdefault("effective_dpi", value.get("dpi", 300))
            value.setdefault("original_effective_dpi", value.get("effective_dpi"))
            value.setdefault("ai_effective_dpi", value.get("effective_dpi"))
            value.setdefault("ai_upscale_factor", 1)
            value.setdefault("frame", FrameTransform().model_dump())
            value.setdefault("has_exposed_area", False)
            value.setdefault("coverage_warning", None)
            value.setdefault("bleed_fill", "neutral")
            value.setdefault("sharpen", False)
        return value


class FrameSaveResult(BaseModel):
    frame: FrameState
    item: PreparedItem


class SmartCropPreset(BaseModel):
    id: Literal["best", "portrait", "fit_inside"]
    label: str
    description: str
    frame: FrameTransform
    bleed_fill: BleedFillMode = "neutral"


class SmartCropResponse(BaseModel):
    art_id: str
    format_id: str
    presets: list[SmartCropPreset]
    recommend_upscale: bool = False
    recommended_scale: Literal[2, 4] | None = None
    # DPI efetivo da arte original (sem contar pixel gerado por IA).
    original_effective_dpi: float | None = None
    # True quando o foco do preset de rosto veio do detector de rosto.
    face_detected: bool = False
