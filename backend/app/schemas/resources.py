from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ProjectFormat = Literal["button_44mm", "square_50mm"]


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    default_format: ProjectFormat = "button_44mm"


class ProjectRecord(BaseModel):
    id: str
    name: str
    description: str | None = None
    default_format: ProjectFormat
    created_at: datetime
    updated_at: datetime


class ArtRecord(BaseModel):
    id: str
    original_name: str
    filename: str
    thumbnail_filename: str
    width: int
    height: int
    size_bytes: int
    uploaded_at: datetime
    project_ids: list[str] = Field(default_factory=list)
    format: Literal["PNG", "JPEG", "WEBP"]
    source_url: str | None = None
    source: str | None = None
    model_config = ConfigDict(extra="forbid")


class ArtBatchDeleteRequest(BaseModel):
    art_ids: list[str] = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> "ArtBatchDeleteRequest":
        if len(set(self.art_ids)) != len(self.art_ids):
            raise ValueError("A seleção contém imagens repetidas.")
        return self


class ArtBatchDeleteResult(BaseModel):
    deleted: int


class ProjectDetail(ProjectRecord):
    arts: list[ArtRecord]


class ProjectArtsLink(BaseModel):
    art_ids: list[str] = Field(default_factory=list)


class BatchDeleteResult(BaseModel):
    deleted: int


class ClearAllResult(BaseModel):
    arts: int
    projects: int
    mockups: int


class ArtEnhanceRequest(BaseModel):
    scale: Literal[2, 4] = 2
    sharpen: bool = True
    replace_original: bool = False


class ArtEnhanceResult(BaseModel):
    art: ArtRecord
    engine: Literal["realesrgan_onnx", "pillow_hq"]
    scale: int
    previous_width: int
    previous_height: int
    new_width: int
    new_height: int


class EnhanceStatusResponse(BaseModel):
    ai_ready: bool
    engine: Literal["realesrgan_onnx", "pillow_hq"]
    model_name: str
