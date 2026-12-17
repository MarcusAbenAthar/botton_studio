from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

from app.schemas.resources import ArtRecord


SearchProvider = Literal["wallhaven", "openverse", "wikimedia", "pexels", "pixabay", "unsplash", "pinterest"]
SearchSourceMode = Literal["all", "open", "api"]


class ImageSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=160)
    limit: int = Field(default=40, ge=1, le=100)
    orientation: Literal["landscape", "portrait", "square"] | None = None
    minimum_width: int | None = Field(default=None, ge=1, le=50000)
    source_mode: SearchSourceMode = "all"
    providers: list[SearchProvider] | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def normalize_query(self) -> "ImageSearchRequest":
        self.query = self.query.strip()
        if not self.query:
            raise ValueError("Informe um termo para buscar imagens.")
        return self


class ImageCandidate(BaseModel):
    id: str
    title: str
    preview_url: HttpUrl
    image_url: HttpUrl
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    source: str


class ImageSearchResponse(BaseModel):
    query: str
    limit: int
    results: list[ImageCandidate]
    warnings: list[str] = Field(default_factory=list)


class ImageDownloadItem(BaseModel):
    # URL permanece texto até o processamento por item para que uma URL inválida
    # produza falha parcial, sem rejeitar o lote inteiro na validação do corpo.
    url: str
    title: str | None = Field(default=None, max_length=200)
    source: str | None = Field(default=None, max_length=100)


class ImageDownloadRequest(BaseModel):
    items: list[ImageDownloadItem] = Field(min_length=1, max_length=100)
    project_id: str | None = None


class ImageDownloadResult(BaseModel):
    url: str
    success: bool
    art: ArtRecord | None = None
    error: str | None = None


class ImageDownloadResponse(BaseModel):
    succeeded: int
    failed: int
    results: list[ImageDownloadResult]
