from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SheetSelection(BaseModel):
    prepared_id: str
    quantity: int = Field(default=1, ge=1, le=500)


class SheetGenerate(BaseModel):
    items: list[SheetSelection] = Field(min_length=1, max_length=500)
    project_id: str | None = None
    paper_size: Literal["A4", "A5"]
    orientation: Literal["portrait", "landscape"] = "portrait"
    fill_mode: Literal["manual", "auto_fill"] = "auto_fill"
    margin_mm: float = Field(default=5.0, ge=0, le=50)
    gap_mm: float = Field(default=3.0, ge=0, le=50)
    dpi: int = Field(default=300, ge=72, le=600)
    show_cut_guides: bool = True
    auto_rotate_fit: bool = True


class SheetPage(BaseModel):
    page_number: int
    filename: str
    image_url: str
    width_mm: float
    height_mm: float
    width_px: int
    height_px: int
    piece_count: int


class SheetRecord(BaseModel):
    id: str
    project_id: str | None
    paper_size: Literal["A4", "A5"]
    orientation: Literal["portrait", "landscape"]
    fill_mode: Literal["manual", "auto_fill"]
    dpi: int
    margin_mm: float
    gap_mm: float
    show_cut_guides: bool
    auto_rotate_fit: bool
    capacity_per_page: int
    total_pieces: int
    total_pages: int
    pages: list[SheetPage]
    created_at: datetime
