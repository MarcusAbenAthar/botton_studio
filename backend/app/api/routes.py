from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from app.core.config import settings
from app.schemas.health import HealthResponse
from app.schemas.mockups import MockupGenerate, MockupRecord
from app.schemas.resources import (
    ArtBatchDeleteRequest,
    ArtBatchDeleteResult,
    ArtEnhanceRequest,
    ArtEnhanceResult,
    ArtRecord,
    BatchDeleteResult,
    ClearAllResult,
    EnhanceJobResponse,
    EnhanceStatusResponse,
    ProjectCreate,
    ProjectDetail,
    ProjectRecord,
)
from app.schemas.preparation import FormatInput, FormatRecord, FormatUpdate, FrameSaveResult, FrameState, FrameUpdate, PreparedItem, PreparationRun, SmartCropResponse
from app.services.enhancement import EnhancementService, get_enhancement_service
from app.services.preparation import PreparationService, get_preparation_service
from app.services.mockups import MockupService, get_mockup_service
from app.services.storage import DiskStorage, get_storage
from app.schemas.sheets import SheetGenerate, SheetRecord
from app.services.sheets import SheetService, get_sheet_service
from app.schemas.exports import ExportRecord, ExportRequest
from app.services.exports import ExportService, get_export_service
from app.schemas.media_search import ImageDownloadRequest, ImageDownloadResponse, ImageSearchRequest, ImageSearchResponse
from app.services.media_search import MediaSearchService, get_media_search_service

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    return HealthResponse(status="ok", service=settings.service_name, version=settings.version)


@router.get("/projects", response_model=list[ProjectRecord], tags=["projects"])
def list_projects(storage: DiskStorage = Depends(get_storage)) -> list[ProjectRecord]:
    return storage.list_projects()


@router.post("/projects", response_model=ProjectRecord, status_code=201, tags=["projects"])
def create_project(payload: ProjectCreate, storage: DiskStorage = Depends(get_storage)) -> ProjectRecord:
    return storage.create_project(payload)


@router.get("/projects/{project_id}", response_model=ProjectDetail, tags=["projects"])
def get_project(project_id: str, storage: DiskStorage = Depends(get_storage)) -> ProjectDetail:
    project, arts = storage.get_project(project_id)
    return ProjectDetail(**project.model_dump(), arts=arts)


@router.delete("/projects/{project_id}", status_code=204, tags=["projects"])
def delete_project(project_id: str, storage: DiskStorage = Depends(get_storage)) -> None:
    storage.delete_project(project_id)


@router.delete("/projects", response_model=BatchDeleteResult, tags=["projects"])
def delete_all_projects(storage: DiskStorage = Depends(get_storage)) -> BatchDeleteResult:
    return BatchDeleteResult(deleted=storage.delete_all_projects())


@router.delete("/projects/{project_id}/arts/{art_id}", status_code=204, tags=["projects"])
def unlink_project_art(project_id: str, art_id: str, storage: DiskStorage = Depends(get_storage)) -> None:
    storage.unlink_art(project_id, art_id)


@router.post("/projects/{project_id}/arts", response_model=list[ArtRecord], tags=["projects"])
async def attach_project_arts(
    project_id: str,
    art_ids: list[str] = Form(default=[]),
    files: list[UploadFile] = File(default=[]),
    storage: DiskStorage = Depends(get_storage),
) -> list[ArtRecord]:
    if files:
        await storage.upload_arts(files, project_id=project_id)
    if art_ids:
        _, arts = storage.link_arts(project_id, art_ids)
        return arts
    _, arts = storage.get_project(project_id)
    return arts


@router.get("/arts", response_model=list[ArtRecord], tags=["arts"])
def list_arts(
    search: str | None = Query(default=None, max_length=200),
    storage: DiskStorage = Depends(get_storage),
) -> list[ArtRecord]:
    return storage.list_arts(search)


@router.post("/arts/upload", response_model=list[ArtRecord], status_code=201, tags=["arts"])
async def upload_arts(
    files: list[UploadFile] = File(...),
    storage: DiskStorage = Depends(get_storage),
) -> list[ArtRecord]:
    return await storage.upload_arts(files)


@router.get("/arts/enhance/status", response_model=EnhanceStatusResponse, tags=["arts"])
def enhance_status(service: EnhancementService = Depends(get_enhancement_service)) -> EnhanceStatusResponse:
    return service.status()


@router.post("/arts/{art_id}/enhance", response_model=ArtEnhanceResult, status_code=201, tags=["arts"])
def enhance_art(
    art_id: str,
    payload: ArtEnhanceRequest,
    service: EnhancementService = Depends(get_enhancement_service),
) -> ArtEnhanceResult:
    """Upscale síncrono (compatibilidade). Para não travar a requisição em CPU,
    prefira o job assíncrono abaixo, que expõe progresso por tiles."""
    return service.enhance_art(art_id, payload)


@router.post("/arts/{art_id}/enhance/jobs", response_model=EnhanceJobResponse, status_code=202, tags=["arts"])
def start_enhance_job(
    art_id: str,
    payload: ArtEnhanceRequest,
    service: EnhancementService = Depends(get_enhancement_service),
) -> EnhanceJobResponse:
    return service.start_enhance_job(art_id, payload)


@router.get("/arts/enhance/jobs/{job_id}", response_model=EnhanceJobResponse, tags=["arts"])
def get_enhance_job(
    job_id: str,
    service: EnhancementService = Depends(get_enhancement_service),
) -> EnhanceJobResponse:
    return service.get_enhance_job(job_id)


@router.post("/arts/batch-delete", response_model=ArtBatchDeleteResult, tags=["arts"])
def delete_arts_batch(payload: ArtBatchDeleteRequest, storage: DiskStorage = Depends(get_storage)) -> ArtBatchDeleteResult:
    return ArtBatchDeleteResult(deleted=storage.delete_arts(payload.art_ids))


@router.delete("/arts/{art_id}", status_code=204, tags=["arts"])
def delete_art(art_id: str, storage: DiskStorage = Depends(get_storage)) -> None:
    storage.delete_art(art_id)


@router.delete("/arts", response_model=BatchDeleteResult, tags=["arts"])
def delete_all_arts(storage: DiskStorage = Depends(get_storage)) -> BatchDeleteResult:
    return BatchDeleteResult(deleted=storage.delete_all_arts())


@router.get("/media/originals/{filename}", include_in_schema=False)
def get_original(filename: str, storage: DiskStorage = Depends(get_storage)) -> FileResponse:
    path = storage.original_path(filename)
    return FileResponse(path)


@router.get("/media/thumbnails/{filename}", include_in_schema=False)
def get_thumbnail(filename: str, storage: DiskStorage = Depends(get_storage)) -> FileResponse:
    path = storage.thumbnail_path(filename)
    return FileResponse(path, media_type="image/webp")


@router.post("/media/search", response_model=ImageSearchResponse, tags=["image-search"])
async def search_external_images(
    payload: ImageSearchRequest,
    service: MediaSearchService = Depends(get_media_search_service),
) -> ImageSearchResponse:
    return await service.search(payload)


@router.post("/media/download", response_model=ImageDownloadResponse, tags=["image-search"])
async def download_external_images(
    payload: ImageDownloadRequest,
    service: MediaSearchService = Depends(get_media_search_service),
    storage: DiskStorage = Depends(get_storage),
) -> ImageDownloadResponse:
    return await service.download(payload, storage)


@router.get("/preparation/formats", response_model=list[FormatRecord], tags=["preparation"])
def list_preparation_formats(service: PreparationService = Depends(get_preparation_service)) -> list[FormatRecord]:
    return service.list_formats()


@router.post("/preparation/formats", response_model=FormatRecord, status_code=201, tags=["preparation"])
def create_preparation_format(
    payload: FormatInput,
    service: PreparationService = Depends(get_preparation_service),
) -> FormatRecord:
    return service.create_format(payload)


@router.put("/preparation/formats/{format_id}", response_model=FormatRecord, tags=["preparation"])
def update_preparation_format(
    format_id: str,
    payload: FormatUpdate,
    service: PreparationService = Depends(get_preparation_service),
) -> FormatRecord:
    return service.update_format(format_id, payload)


@router.delete("/preparation/formats/{format_id}", status_code=204, tags=["preparation"])
def delete_preparation_format(
    format_id: str,
    service: PreparationService = Depends(get_preparation_service),
) -> None:
    service.delete_format(format_id)


@router.post("/preparation/run", response_model=list[PreparedItem], status_code=201, tags=["preparation"])
def run_preparation(
    payload: PreparationRun,
    service: PreparationService = Depends(get_preparation_service),
) -> list[PreparedItem]:
    return service.run(payload)


@router.get("/preparation/items", response_model=list[PreparedItem], tags=["preparation"])
def list_prepared_items(
    project_id: str | None = None,
    art_id: str | None = None,
    service: PreparationService = Depends(get_preparation_service),
) -> list[PreparedItem]:
    return service.list_items(project_id=project_id, art_id=art_id)


@router.delete("/preparation/items/{prepared_id}", status_code=204, tags=["preparation"])
def delete_prepared_item(prepared_id: str, service: PreparationService = Depends(get_preparation_service)) -> None:
    service.delete_item(prepared_id)


@router.delete("/preparation/items", response_model=BatchDeleteResult, tags=["preparation"])
def delete_all_prepared_items(
    project_id: str | None = None,
    service: PreparationService = Depends(get_preparation_service),
) -> BatchDeleteResult:
    return BatchDeleteResult(deleted=service.delete_all_items(project_id=project_id))


@router.get("/preparation/frame", response_model=FrameState, tags=["preparation"])
def get_preparation_frame(
    art_id: str = Query(min_length=1),
    format_id: str = Query(min_length=1),
    project_id: str | None = None,
    service: PreparationService = Depends(get_preparation_service),
) -> FrameState:
    return service.get_frame(art_id, format_id, project_id)


@router.put("/preparation/frame", response_model=FrameSaveResult, tags=["preparation"])
def save_preparation_frame(
    payload: FrameUpdate,
    service: PreparationService = Depends(get_preparation_service),
) -> FrameSaveResult:
    return service.update_frame(payload)


@router.get("/preparation/smart-crop", response_model=SmartCropResponse, tags=["preparation"])
def get_smart_crop(
    art_id: str = Query(min_length=1),
    format_id: str = Query(min_length=1),
    preparation: PreparationService = Depends(get_preparation_service),
    enhancement: EnhancementService = Depends(get_enhancement_service),
) -> SmartCropResponse:
    format_record = preparation.get_format(format_id)
    return enhancement.smart_crops(art_id, format_record)


@router.get("/preparation/media/{filename}", include_in_schema=False)
def get_prepared_media(
    filename: str,
    service: PreparationService = Depends(get_preparation_service),
) -> FileResponse:
    path = service.media_path(filename)
    return FileResponse(path, media_type="image/png")


@router.post("/mockups/generate", response_model=list[MockupRecord], status_code=201, tags=["mockups"])
def generate_mockups(
    payload: MockupGenerate,
    service: MockupService = Depends(get_mockup_service),
) -> list[MockupRecord]:
    return service.generate(payload)


@router.get("/mockups", response_model=list[MockupRecord], tags=["mockups"])
def list_mockups(
    project_id: str | None = None,
    art_id: str | None = None,
    service: MockupService = Depends(get_mockup_service),
) -> list[MockupRecord]:
    return service.list_items(project_id=project_id, art_id=art_id)


@router.delete("/mockups", response_model=BatchDeleteResult, tags=["mockups"])
def delete_all_mockups(service: MockupService = Depends(get_mockup_service)) -> BatchDeleteResult:
    return BatchDeleteResult(deleted=service.delete_all_mockups())


@router.delete("/mockups/{mockup_id}", status_code=204, tags=["mockups"])
def delete_mockup(mockup_id: str, service: MockupService = Depends(get_mockup_service)) -> None:
    service.delete_item(mockup_id)


@router.get("/mockups/media/{filename}", include_in_schema=False)
def get_mockup_media(
    filename: str,
    service: MockupService = Depends(get_mockup_service),
) -> FileResponse:
    return FileResponse(service.media_path(filename), media_type="image/webp")


@router.post("/sheets/generate", response_model=SheetRecord, status_code=201, tags=["sheets"])
def generate_sheets(
    payload: SheetGenerate,
    service: SheetService = Depends(get_sheet_service),
) -> SheetRecord:
    return service.generate(payload)


@router.get("/sheets", response_model=list[SheetRecord], tags=["sheets"])
def list_sheets(
    project_id: str | None = None,
    service: SheetService = Depends(get_sheet_service),
) -> list[SheetRecord]:
    return service.list_items(project_id)


@router.get("/sheets/media/{filename}", include_in_schema=False)
def get_sheet_media(filename: str, service: SheetService = Depends(get_sheet_service)) -> FileResponse:
    return FileResponse(service.media_path(filename), media_type="image/png")


@router.post("/exports", response_model=ExportRecord, status_code=201, tags=["exports"])
def create_export(payload: ExportRequest, service: ExportService = Depends(get_export_service)) -> ExportRecord:
    return service.generate(payload)


@router.get("/exports", response_model=list[ExportRecord], tags=["exports"])
def list_exports(project_id: str | None = None, service: ExportService = Depends(get_export_service)) -> list[ExportRecord]:
    return service.list_items(project_id)


@router.get("/exports/{export_id}/download", include_in_schema=False)
def download_export(export_id: str, service: ExportService = Depends(get_export_service)) -> FileResponse:
    path, filename = service.download_path(export_id)
    return FileResponse(path, media_type="application/zip", filename=filename)


@router.delete("/reset", response_model=ClearAllResult, tags=["reset"])
def clear_all(
    storage: DiskStorage = Depends(get_storage),
    mockup_service: MockupService = Depends(get_mockup_service),
) -> ClearAllResult:
    """Limpa tudo: apaga todas as artes, projetos e mockups."""
    result = storage.clear_all()
    # Garante que os metadados de mockup também sejam recriados vazios pelo serviço
    mockup_service.delete_all_mockups()
    return ClearAllResult(
        arts=result["arts"],
        projects=result["projects"],
        mockups=result["mockups"],
    )
