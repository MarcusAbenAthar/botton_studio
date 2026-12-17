import json
import io
import re
import threading
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.schemas.resources import ArtRecord, ProjectCreate, ProjectRecord

ALLOWED_EXTENSIONS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
ALLOWED_CONTENT_TYPES = {"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP"}
MAX_FILE_SIZE = 25 * 1024 * 1024
_STORAGE_LOCK = threading.RLock()


class DiskStorage:
    """Persist project and artwork metadata in local JSON files."""

    def __init__(self, root: Path):
        self.root = root
        self.projects_dir = root / "projects"
        self.library_dir = root / "library"
        self.originals_dir = self.library_dir / "originals"
        self.thumbnails_dir = self.library_dir / "thumbnails"
        self.arts_file = self.library_dir / "arts.json"
        self._lock = _STORAGE_LOCK
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.originals_dir.mkdir(parents=True, exist_ok=True)
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            if not self.arts_file.exists():
                self._write_json(self.arts_file, [])

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @staticmethod
    def _write_json(path: Path, data: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    def _read_arts(self) -> list[ArtRecord]:
        try:
            raw = json.loads(self.arts_file.read_text(encoding="utf-8"))
            return [ArtRecord.model_validate(item) for item in raw]
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler a biblioteca de artes.") from exc

    def _save_arts(self, arts: list[ArtRecord]) -> None:
        self._write_json(self.arts_file, [art.model_dump(mode="json") for art in arts])

    def _project_path(self, project_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", project_id):
            raise HTTPException(status_code=404, detail="Projeto não encontrado.")
        return self.projects_dir / project_id / "project.json"

    def _read_project(self, project_id: str) -> ProjectRecord:
        path = self._project_path(project_id)
        try:
            return ProjectRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Projeto não encontrado.") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler o projeto.") from exc

    def list_projects(self) -> list[ProjectRecord]:
        projects: list[ProjectRecord] = []
        for project_file in self.projects_dir.glob("*/project.json"):
            try:
                projects.append(ProjectRecord.model_validate_json(project_file.read_text(encoding="utf-8")))
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=500, detail="Não foi possível ler um projeto salvo.") from exc
        return sorted(projects, key=lambda item: item.updated_at, reverse=True)

    def create_project(self, data: ProjectCreate) -> ProjectRecord:
        name = data.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Informe um nome para o projeto.")
        now = self._now()
        project = ProjectRecord(
            id=uuid.uuid4().hex,
            name=name,
            description=data.description.strip() if data.description and data.description.strip() else None,
            default_format=data.default_format,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._write_json(self.projects_dir / project.id / "project.json", project.model_dump(mode="json"))
        return project

    def get_project(self, project_id: str) -> tuple[ProjectRecord, list[ArtRecord]]:
        project = self._read_project(project_id)
        arts = [art for art in self._read_arts() if project_id in art.project_ids]
        return project, arts

    def delete_project(self, project_id: str) -> None:
        self._read_project(project_id)
        with self._lock:
            arts = self._read_arts()
            for art in arts:
                if project_id in art.project_ids:
                    art.project_ids.remove(project_id)
            self._save_arts(arts)
            project_dir = self.projects_dir / project_id
            for child in project_dir.iterdir():
                if child.is_file():
                    child.unlink()
            project_dir.rmdir()

    def list_arts(self, search: str | None = None) -> list[ArtRecord]:
        arts = self._read_arts()
        if search:
            needle = search.casefold().strip()
            arts = [art for art in arts if needle in art.original_name.casefold()]
        return sorted(arts, key=lambda art: art.uploaded_at, reverse=True)

    @staticmethod
    async def _read_upload(upload: UploadFile) -> tuple[bytes, str, int, int]:
        name = Path(upload.filename or "").name
        extension = Path(name).suffix.casefold()
        expected_format = ALLOWED_EXTENSIONS.get(extension)
        expected_mime = ALLOWED_CONTENT_TYPES.get((upload.content_type or "").casefold())
        if not expected_format or expected_mime != expected_format:
            raise HTTPException(status_code=415, detail=f"Arquivo não permitido: {name or 'sem nome'}. Envie PNG, JPG ou WEBP.")
        content = await upload.read(MAX_FILE_SIZE + 1)
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail=f"O arquivo {name} ultrapassa o limite de 25 MB.")
        if not content:
            raise HTTPException(status_code=422, detail=f"O arquivo {name} está vazio.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                image = Image.open(io.BytesIO(content))
                actual_format = image.format
                image.verify()
                image = Image.open(io.BytesIO(content))
                image = ImageOps.exif_transpose(image)
                width, height = image.size
                image.load()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
            raise HTTPException(status_code=422, detail=f"O arquivo {name} não contém uma imagem válida.") from exc
        if actual_format != expected_format:
            raise HTTPException(status_code=415, detail=f"A extensão ou o tipo do arquivo {name} não corresponde à imagem.")
        return content, actual_format, width, height

    async def upload_arts(self, uploads: list[UploadFile], project_id: str | None = None) -> list[ArtRecord]:
        if not uploads:
            raise HTTPException(status_code=422, detail="Selecione ao menos uma imagem.")
        if project_id:
            self._read_project(project_id)
        prepared: list[tuple[UploadFile, bytes, str, int, int]] = []
        for upload in uploads:
            content, image_format, width, height = await self._read_upload(upload)
            prepared.append((upload, content, image_format, width, height))

        saved_paths: list[Path] = []
        new_records: list[ArtRecord] = []
        try:
            for upload, content, image_format, width, height in prepared:
                art_id = uuid.uuid4().hex
                extension = ".jpg" if image_format == "JPEG" else f".{image_format.lower()}"
                filename = f"{art_id}{extension}"
                thumbnail_filename = f"{art_id}.webp"
                original_path = self.originals_dir / filename
                thumbnail_path = self.thumbnails_dir / thumbnail_filename
                original_path.write_bytes(content)
                saved_paths.append(original_path)
                with Image.open(io.BytesIO(content)) as image:
                    image = ImageOps.exif_transpose(image).convert("RGB" if image_format == "JPEG" else "RGBA")
                    image.thumbnail((400, 400), Image.Resampling.LANCZOS)
                    image.save(thumbnail_path, format="WEBP", quality=78, method=5)
                saved_paths.append(thumbnail_path)
                new_records.append(ArtRecord(
                    id=art_id,
                    original_name=Path(upload.filename or "imagem").name,
                    filename=filename,
                    thumbnail_filename=thumbnail_filename,
                    width=width,
                    height=height,
                    size_bytes=len(content),
                    uploaded_at=self._now(),
                    project_ids=[project_id] if project_id else [],
                    format=image_format,
                ))
            with self._lock:
                self._save_arts(self._read_arts() + new_records)
        except Exception:
            for path in saved_paths:
                path.unlink(missing_ok=True)
            raise
        return new_records

    @staticmethod
    def _build_thumbnail(content: bytes, image_format: str, thumbnail_path: Path) -> None:
        with Image.open(io.BytesIO(content)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB" if image_format == "JPEG" else "RGBA")
            image.thumbnail((400, 400), Image.Resampling.LANCZOS)
            image.save(thumbnail_path, format="WEBP", quality=78, method=5)

    def create_derived_art(
        self,
        *,
        original_name: str,
        content: bytes,
        image_format: str,
        width: int,
        height: int,
        project_ids: list[str] | None = None,
        source: str | None = None,
        source_url: str | None = None,
    ) -> ArtRecord:
        art_id = uuid.uuid4().hex
        extension = ".jpg" if image_format == "JPEG" else f".{image_format.lower()}"
        filename = f"{art_id}{extension}"
        thumbnail_filename = f"{art_id}.webp"
        original_path = self.originals_dir / filename
        thumbnail_path = self.thumbnails_dir / thumbnail_filename
        try:
            original_path.write_bytes(content)
            self._build_thumbnail(content, image_format, thumbnail_path)
            record = ArtRecord(
                id=art_id,
                original_name=Path(original_name).name,
                filename=filename,
                thumbnail_filename=thumbnail_filename,
                width=width,
                height=height,
                size_bytes=len(content),
                uploaded_at=self._now(),
                project_ids=list(dict.fromkeys(project_ids or [])),
                format=image_format,
                source=source,
                source_url=source_url,
            )
            with self._lock:
                self._save_arts(self._read_arts() + [record])
            return record
        except Exception:
            original_path.unlink(missing_ok=True)
            thumbnail_path.unlink(missing_ok=True)
            raise

    def replace_art_image(self, art_id: str, content: bytes, image_format: str, width: int, height: int) -> ArtRecord:
        with self._lock:
            arts = self._read_arts()
            current = next((item for item in arts if item.id == art_id), None)
            if current is None:
                raise HTTPException(status_code=404, detail="Arte não encontrada.")
            extension = ".jpg" if image_format == "JPEG" else f".{image_format.lower()}"
            new_filename = f"{art_id}_{uuid.uuid4().hex[:8]}{extension}"
            new_thumb = f"{art_id}_{uuid.uuid4().hex[:8]}.webp"
            new_orig_path = self.originals_dir / new_filename
            new_thumb_path = self.thumbnails_dir / new_thumb
            try:
                new_orig_path.write_bytes(content)
                self._build_thumbnail(content, image_format, new_thumb_path)
                updated = current.model_copy(
                    update={
                        "filename": new_filename,
                        "thumbnail_filename": new_thumb,
                        "width": width,
                        "height": height,
                        "size_bytes": len(content),
                        "format": image_format,
                    }
                )
                self._save_arts([updated if item.id == art_id else item for item in arts])
            except Exception:
                new_orig_path.unlink(missing_ok=True)
                new_thumb_path.unlink(missing_ok=True)
                raise
            (self.originals_dir / current.filename).unlink(missing_ok=True)
            (self.thumbnails_dir / current.thumbnail_filename).unlink(missing_ok=True)
            return updated

    def link_arts(self, project_id: str, art_ids: list[str]) -> tuple[ProjectRecord, list[ArtRecord]]:
        with self._lock:
            project = self._read_project(project_id)
            arts = self._read_arts()
            available = {art.id for art in arts}
            missing = set(art_ids) - available
            if missing:
                raise HTTPException(status_code=404, detail="Uma ou mais artes não foram encontradas na biblioteca.")
            for art in arts:
                if art.id in art_ids and project_id not in art.project_ids:
                    art.project_ids.append(project_id)
            self._save_arts(arts)
            now = self._now()
            project = project.model_copy(update={"updated_at": now})
            self._write_json(self._project_path(project_id), project.model_dump(mode="json"))
        return project, [art for art in arts if project_id in art.project_ids]

    def set_art_source(self, art_id: str, source_url: str, source: str | None = None) -> ArtRecord:
        with self._lock:
            arts = self._read_arts()
            art = next((item for item in arts if item.id == art_id), None)
            if art is None:
                raise HTTPException(status_code=404, detail="Arte não encontrada.")
            updated = art.model_copy(update={"source_url": source_url, "source": source})
            self._save_arts([updated if item.id == art_id else item for item in arts])
        return updated

    def unlink_art(self, project_id: str, art_id: str) -> None:
        with self._lock:
            project = self._read_project(project_id)
            arts = self._read_arts()
            art = next((item for item in arts if item.id == art_id), None)
            if art is None:
                raise HTTPException(status_code=404, detail="Arte não encontrada.")
            if project_id not in art.project_ids:
                raise HTTPException(status_code=404, detail="A arte não está vinculada a este projeto.")
            art.project_ids.remove(project_id)
            self._save_arts(arts)
            updated = project.model_copy(update={"updated_at": self._now()})
            self._write_json(self._project_path(project_id), updated.model_dump(mode="json"))

    def delete_art(self, art_id: str) -> None:
        self.delete_arts([art_id])

    def delete_arts(self, art_ids: list[str]) -> int:
        requested_ids = set(art_ids)
        if not requested_ids:
            raise HTTPException(status_code=422, detail="Selecione ao menos uma imagem para excluir.")
        with self._lock:
            arts = self._read_arts()
            available = {item.id for item in arts}
            missing = requested_ids - available
            if missing:
                raise HTTPException(status_code=404, detail="Uma ou mais imagens selecionadas não foram encontradas.")
            selected = [item for item in arts if item.id in requested_ids]
            self._save_arts([item for item in arts if item.id not in requested_ids])
            for art in selected:
                for filename, directory in ((art.filename, self.originals_dir), (art.thumbnail_filename, self.thumbnails_dir)):
                    target = directory / filename
                    if target.parent == directory:
                        target.unlink(missing_ok=True)
        return len(selected)

    def delete_all_arts(self) -> int:
        """Apaga todas as artes da biblioteca e seus arquivos de mídia."""
        with self._lock:
            arts = self._read_arts()
            count = len(arts)
            if count == 0:
                return 0
            self._save_arts([])
            for art in arts:
                for filename, directory in ((art.filename, self.originals_dir), (art.thumbnail_filename, self.thumbnails_dir)):
                    target = directory / filename
                    if target.parent == directory:
                        target.unlink(missing_ok=True)
        return count

    def delete_all_projects(self) -> int:
        """Apaga todos os projetos (desvinculando artes, sem excluir as artes)."""
        with self._lock:
            projects = list(self.projects_dir.glob("*/project.json"))
            count = len(projects)
            if count == 0:
                return 0
            arts = self._read_arts()
            for art in arts:
                art.project_ids = []
            self._save_arts(arts)
            for project_file in projects:
                project_dir = project_file.parent
                for child in project_dir.iterdir():
                    if child.is_file():
                        child.unlink()
                project_dir.rmdir()
        return count

    def clear_all(self) -> dict[str, int]:
        """Limpa tudo: apaga todas as artes, todos os projetos e todos os mockups."""
        arts_deleted = self.delete_all_arts()
        projects_deleted = self.delete_all_projects()
        mockups_deleted = self._delete_all_mockups_files()
        return {
            "arts": arts_deleted,
            "projects": projects_deleted,
            "mockups": mockups_deleted,
        }

    def _delete_all_mockups_files(self) -> int:
        """Remove o arquivo de metadados e as imagens de mockup (sem service dependency)."""
        mockups_dir = self.root / "mockups"
        if not mockups_dir.is_dir():
            return 0
        images_dir = mockups_dir / "images"
        count = 0
        if images_dir.is_dir():
            for image_file in images_dir.glob("*.webp"):
                image_file.unlink(missing_ok=True)
                count += 1
        items_file = mockups_dir / "mockups.json"
        styles_file = mockups_dir / "styles.json"
        if items_file.exists():
            items_file.unlink(missing_ok=True)
        if styles_file.exists():
            styles_file.unlink(missing_ok=True)
        return count

    def original_path(self, filename: str) -> Path:
        return self._safe_media_path(self.originals_dir, filename)

    def thumbnail_path(self, filename: str) -> Path:
        return self._safe_media_path(self.thumbnails_dir, filename)

    @staticmethod
    def _safe_media_path(directory: Path, filename: str) -> Path:
        if Path(filename).name != filename:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        path = directory / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
        return path


def get_storage() -> DiskStorage:
    return DiskStorage(settings.storage_dir)
