from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

MockupStyle = Literal["studio_pin_duo", "studio_single", "matte_soft"]
SavedMockupStyle = MockupStyle | Literal["studio_clean"]


class MockupGenerate(BaseModel):
    art_ids: list[str] = Field(min_length=1, max_length=50)
    format_id: str | None = None
    project_id: str | None = None
    style: MockupStyle = "studio_pin_duo"


class MockupRecord(BaseModel):
    id: str
    art_id: str
    art_name: str
    format_id: str
    format_name: str
    project_id: str | None = None
    style: SavedMockupStyle
    shape: Literal["circular", "rectangular"]
    width_mm: float
    height_mm: float
    width_px: int
    height_px: int
    canvas_width_px: int
    canvas_height_px: int
    image_filename: str
    image_url: str
    created_at: datetime
