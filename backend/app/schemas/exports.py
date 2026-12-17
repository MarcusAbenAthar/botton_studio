from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class ExportRequest(BaseModel):
    project_id: str | None = None
    include_sheets: bool = True
    include_prepared: bool = True
    include_mockups: bool = False
    sheet_ids: list[str] | None = Field(default=None, max_length=500)
    prepared_ids: list[str] | None = Field(default=None, max_length=1000)
    mockup_ids: list[str] | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_selection(self) -> "ExportRequest":
        if not (self.include_sheets or self.include_prepared or self.include_mockups):
            raise ValueError("Selecione pelo menos uma categoria de arquivos para exportar.")
        return self


class ExportRecord(BaseModel):
    id: str
    project_id: str | None
    project_name: str | None
    filename: str
    download_url: str
    included_sheets: int
    included_prepared: int
    included_mockups: int
    files: list[str]
    created_at: datetime
