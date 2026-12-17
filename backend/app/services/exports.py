import json
import re
import unicodedata
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, HTTPException

from app.schemas.exports import ExportRecord, ExportRequest
from app.schemas.preparation import PreparedItem
from app.schemas.sheets import SheetRecord
from app.schemas.mockups import MockupRecord
from app.services.mockups import MockupService, get_mockup_service
from app.services.preparation import PreparationService, get_preparation_service
from app.services.sheets import SheetService, get_sheet_service
from app.services.storage import DiskStorage, get_storage


class ExportService:
    def __init__(self, storage: DiskStorage, preparation: PreparationService, mockups: MockupService, sheets: SheetService):
        self.storage = storage
        self.preparation = preparation
        self.mockups = mockups
        self.sheets = sheets
        self.root = storage.root / "exports"
        self.archives = self.root / "packages"
        self.records_file = self.root / "exports.json"
        self.archives.mkdir(parents=True, exist_ok=True)
        if not self.records_file.exists():
            self.storage._write_json(self.records_file, [])

    def _read(self) -> list[ExportRecord]:
        try:
            return [ExportRecord.model_validate(x) for x in json.loads(self.records_file.read_text(encoding="utf-8"))]
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler o histórico de exportações.") from exc

    @staticmethod
    def safe_name(value: str, fallback: str = "arquivo") -> str:
        normalized = unicodedata.normalize("NFC", Path(value).name)
        stem = Path(normalized).stem
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" ._")
        stem = re.sub(r"\s+", "_", stem)
        return (stem[:80] or fallback)

    def _safe_source(self, path: Path) -> Path:
        resolved = path.resolve()
        root = self.storage.root.resolve()
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise HTTPException(status_code=404, detail="Um dos arquivos selecionados não está disponível no armazenamento.")
        return resolved

    @staticmethod
    def _select(records: list, selected_ids: list[str] | None, id_attr: str, category: str):
        if selected_ids is None:
            return records
        if len(set(selected_ids)) != len(selected_ids):
            raise HTTPException(status_code=422, detail=f"A seleção de {category} contém itens repetidos.")
        by_id = {getattr(item, id_attr): item for item in records}
        missing = set(selected_ids) - by_id.keys()
        if missing:
            raise HTTPException(status_code=404, detail=f"Uma ou mais {category} selecionadas não foram encontradas.")
        return [by_id[item_id] for item_id in selected_ids]

    def list_items(self, project_id: str | None = None) -> list[ExportRecord]:
        records = self._read()
        if project_id:
            records = [item for item in records if item.project_id == project_id]
        return sorted(records, key=lambda item: item.created_at, reverse=True)

    def generate(self, request: ExportRequest) -> ExportRecord:
        project = None
        project_art_ids: set[str] | None = None
        if request.project_id:
            project, arts = self.storage.get_project(request.project_id)
            project_art_ids = {art.id for art in arts}

        sheets = self.sheets.list_items(request.project_id) if request.include_sheets else []
        prepared = self.preparation.list_items(project_id=request.project_id) if request.include_prepared else []
        mockups = self.mockups.list_items(project_id=request.project_id) if request.include_mockups else []
        if project_art_ids is not None:
            # Preparações globais só entram no pacote do projeto se a arte estiver vinculada.
            prepared = [item for item in prepared if item.project_id == request.project_id or item.art_id in project_art_ids]

        sheets = self._select(sheets, request.sheet_ids, "id", "cartelas") if request.include_sheets else []
        prepared = self._select(prepared, request.prepared_ids, "id", "preparações") if request.include_prepared else []
        mockups = self._select(mockups, request.mockup_ids, "id", "mockups") if request.include_mockups else []

        if request.project_id:
            if any(item.project_id != request.project_id for item in sheets):
                raise HTTPException(status_code=422, detail="A cartela selecionada não pertence ao projeto informado.")
            if any(item.project_id not in (None, request.project_id) or item.art_id not in (project_art_ids or set()) for item in prepared):
                raise HTTPException(status_code=422, detail="Uma preparação selecionada não pertence ao projeto informado.")
            if any(item.project_id != request.project_id for item in mockups):
                raise HTTPException(status_code=422, detail="Um mockup selecionado não pertence ao projeto informado.")

        files: list[tuple[Path, str, dict]] = []
        for sheet in sheets:
            for page in sheet.pages:
                source = self._safe_source(self.sheets.media_path(page.filename))
                arcname = f"cartelas/{sheet.id}/{page.filename}"
                files.append((source, arcname, {"categoria": "cartela", "id": sheet.id, "pagina": page.page_number, "papel": sheet.paper_size, "orientacao": sheet.orientation, "dpi": sheet.dpi}))
        for item in prepared:
            source = self._safe_source(self.preparation.media_path(item.image_filename))
            art_part = self.safe_name(item.art_name, item.art_id)
            arcname = f"preparadas/{art_part}_{item.art_id[:8]}/{item.format_id}_{item.id}.png"
            files.append((source, arcname, {"categoria": "preparacao", "id": item.id, "arte": item.art_name, "formato": item.format_name, "projeto": item.project_id, "formato_id": item.format_id, "dpi": item.dpi}))
        for item in mockups:
            source = self._safe_source(self.mockups.media_path(item.image_filename))
            art_part = self.safe_name(item.art_name, item.art_id)
            arcname = f"mockups/{art_part}_{item.art_id[:8]}/{item.style}_{item.id}.webp"
            files.append((source, arcname, {"categoria": "mockup", "id": item.id, "arte": item.art_name, "formato": item.format_name, "estilo": item.style}))
        if not files:
            raise HTTPException(status_code=422, detail="Não há arquivos disponíveis para incluir no pacote com as opções selecionadas.")

        export_id = uuid.uuid4().hex
        filename = f"botton-studio_{export_id}.zip"
        archive_path = self.archives / filename
        temporary = self.archives / f".{export_id}.tmp"
        manifest = {
            "produto": "Botton Studio",
            "exportacao_id": export_id,
            "criado_em": datetime.now(UTC).isoformat(),
            "projeto": ({"id": project.id, "nome": project.name} if project else None),
            "cartelas": [{"id": item.id, "papel": item.paper_size, "orientacao": item.orientation, "modo": item.fill_mode, "dpi": item.dpi, "margem_mm": item.margin_mm, "espacamento_mm": item.gap_mm, "guias_de_corte": item.show_cut_guides, "rotacao_automatica": item.auto_rotate_fit, "capacidade_por_folha": item.capacity_per_page, "paginas": item.total_pages, "pecas": item.total_pieces} for item in sheets],
            "preparacoes": [{"id": item.id, "arte": item.art_name, "formato": item.format_name, "dimensoes_corte_mm": {"largura": item.cut_area.width_mm, "altura": item.cut_area.height_mm}, "dpi": item.dpi} for item in prepared],
            "mockups": [{"id": item.id, "arte": item.art_name, "formato": item.format_name, "estilo": item.style} for item in mockups],
            "arquivos": [entry[1] for entry in files],
        }
        try:
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for source, arcname, _ in files:
                    archive.write(source, arcname)
                archive.writestr("manifesto.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
            with zipfile.ZipFile(temporary, "r") as archive:
                bad_file = archive.testzip()
                if bad_file is not None:
                    raise OSError(f"Arquivo inválido no pacote: {bad_file}")
            temporary.replace(archive_path)
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            archive_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail="Não foi possível montar o pacote ZIP.") from exc

        record = ExportRecord(
            id=export_id, project_id=request.project_id, project_name=project.name if project else None,
            filename=filename, download_url=f"/api/exports/{export_id}/download",
            included_sheets=len(sheets), included_prepared=len(prepared), included_mockups=len(mockups),
            files=[entry[1] for entry in files] + ["manifesto.json"], created_at=datetime.now(UTC),
        )
        try:
            with self.storage._lock:
                self.storage._write_json(self.records_file, [record.model_dump(mode="json"), *[x.model_dump(mode="json") for x in self._read()]])
        except Exception:
            archive_path.unlink(missing_ok=True)
            raise
        return record

    def download_path(self, export_id: str) -> tuple[Path, str]:
        item = next((x for x in self._read() if x.id == export_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="Pacote de exportação não encontrado.")
        path = self.archives / item.filename
        if Path(item.filename).name != item.filename or not path.is_file():
            raise HTTPException(status_code=404, detail="Arquivo do pacote não encontrado.")
        return path, item.filename


def get_export_service(
    storage: DiskStorage = Depends(get_storage),
    preparation: PreparationService = Depends(get_preparation_service),
    mockups: MockupService = Depends(get_mockup_service),
    sheets: SheetService = Depends(get_sheet_service),
) -> ExportService:
    return ExportService(storage, preparation, mockups, sheets)
