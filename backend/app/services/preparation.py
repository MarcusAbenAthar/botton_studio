import io
import json
import math
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, HTTPException
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from app.schemas.preparation import (
    BleedFillMode,
    FormatInput,
    FormatRecord,
    FormatUpdate,
    FrameSaveResult,
    FrameState,
    FrameTransform,
    FrameUpdate,
    PreparedItem,
    PreparationRun,
)
from app.services.geometry import calculate_format_geometry
from app.services.storage import DiskStorage, get_storage

DEFAULT_FORMATS = (
    {
        "id": "button_44mm",
        "name": "Botton circular 44 mm",
        "shape": "circular",
        "width_mm": 44.0,
        "height_mm": 44.0,
        "bleed_mm": 5.0,
        "safe_margin_mm": 3.0,
        "dpi": 300,
        "is_default": True,
    },
    {
        "id": "square_50mm",
        "name": "Quadrado 5 × 5 cm",
        "shape": "rectangular",
        "width_mm": 50.0,
        "height_mm": 50.0,
        # 4 mm: margem mais segura para corte manual do ímã quadrado.
        # Vale só para instalações novas; formats.json existente não é alterado.
        "bleed_mm": 4.0,
        "safe_margin_mm": 3.0,
        "dpi": 300,
        "is_default": True,
    },
)


class PreparationService:
    def __init__(self, storage: DiskStorage):
        self.storage = storage
        self.root = storage.root
        self.formats_file = self.root / "formats.json"
        self.prepared_dir = self.root / "prepared"
        self.frames_file = self.prepared_dir / "frames.json"
        self.items_dir = self.prepared_dir / "items"
        self.images_dir = self.prepared_dir / "images"
        self.items_dir.mkdir(parents=True, exist_ok=True)
        self.images_dir.mkdir(parents=True, exist_ok=True)
        with self.storage._lock:
            if not self.formats_file.exists():
                now = datetime.now(UTC)
                records = [FormatRecord(**item, created_at=now, updated_at=now) for item in DEFAULT_FORMATS]
                self._save_formats(records)

    def _read_formats(self) -> list[FormatRecord]:
        try:
            raw = json.loads(self.formats_file.read_text(encoding="utf-8"))
            return [FormatRecord.model_validate(item) for item in raw]
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler os formatos salvos.") from exc

    def _save_formats(self, formats: list[FormatRecord]) -> None:
        self.storage._write_json(self.formats_file, [item.model_dump(mode="json") for item in formats])

    def _read_frames(self) -> list[FrameState]:
        if not self.frames_file.exists():
            return []
        try:
            raw = json.loads(self.frames_file.read_text(encoding="utf-8"))
            return [FrameState.model_validate(item) for item in raw]
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler os enquadramentos salvos.") from exc

    def _save_frames(self, frames: list[FrameState]) -> None:
        self.storage._write_json(self.frames_file, [item.model_dump(mode="json") for item in frames])

    @staticmethod
    def _frame_key_matches(frame: FrameState, art_id: str, format_id: str, project_id: str | None) -> bool:
        return frame.art_id == art_id and frame.format_id == format_id and frame.project_id == project_id

    def _find_frame(self, art_id: str, format_id: str, project_id: str | None) -> FrameState | None:
        frames = self._read_frames()
        exact = next((item for item in frames if self._frame_key_matches(item, art_id, format_id, project_id)), None)
        if exact is not None:
            return exact
        matching = [item for item in frames if item.art_id == art_id and item.format_id == format_id]
        if project_id is not None:
            return next((item for item in matching if item.project_id is None), None)
        global_frame = next((item for item in matching if item.project_id is None), None)
        if global_frame is not None:
            return global_frame
        scoped = [item for item in matching if item.project_id is not None]
        if len(scoped) == 1:
            return scoped[0]
        if len(scoped) > 1:
            raise HTTPException(
                status_code=409,
                detail="Esta arte tem enquadramentos diferentes em vários projetos. Informe o projeto para escolher o correto.",
            )
        return None

    def get_frame(self, art_id: str, format_id: str, project_id: str | None = None) -> FrameState:
        self.get_format(format_id)
        art = next((item for item in self.storage.list_arts() if item.id == art_id), None)
        if art is None:
            raise HTTPException(status_code=404, detail="Arte não encontrada.")
        if project_id:
            _, project_arts = self.storage.get_project(project_id)
            if art_id not in {item.id for item in project_arts}:
                raise HTTPException(status_code=404, detail="A arte não está vinculada a este projeto.")
        saved = self._find_frame(art_id, format_id, project_id)
        if saved:
            return saved
        return FrameState(
            art_id=art_id,
            format_id=format_id,
            project_id=project_id,
            updated_at=datetime.now(UTC),
        )

    def update_frame(self, payload: FrameUpdate) -> FrameSaveResult:
        format_record = self.get_format(payload.format_id)
        art = next((item for item in self.storage.list_arts() if item.id == payload.art_id), None)
        if art is None:
            raise HTTPException(status_code=404, detail="Arte não encontrada.")
        if payload.project_id:
            _, project_arts = self.storage.get_project(payload.project_id)
            if payload.art_id not in {item.id for item in project_arts}:
                raise HTTPException(status_code=404, detail="A arte não está vinculada a este projeto.")

        requested = FrameTransform() if payload.reset else FrameTransform(
            offset_x_norm=payload.offset_x_norm,
            offset_y_norm=payload.offset_y_norm,
            scale=payload.scale,
            rotation_deg=payload.rotation_deg,
        )
        bleed_fill: BleedFillMode = "neutral" if payload.reset else payload.bleed_fill
        sharpen = False if payload.reset else payload.sharpen
        item = self._prepare_art(art, format_record, payload.project_id, requested, bleed_fill=bleed_fill, sharpen=sharpen)
        frame_record = FrameState(
            art_id=payload.art_id,
            format_id=payload.format_id,
            project_id=payload.project_id,
            bleed_fill=bleed_fill,
            sharpen=sharpen,
            **item.frame.model_dump(),
            updated_at=datetime.now(UTC),
        )
        item_path = self.items_dir / f"{item.id}.json"
        with self.storage._lock:
            try:
                self._save_prepared_item(item)
                frames = self._read_frames()
                frames = [frame for frame in frames if not self._frame_key_matches(frame, payload.art_id, payload.format_id, payload.project_id)]
                frames.append(frame_record)
                self._save_frames(frames)
            except Exception:
                item_path.unlink(missing_ok=True)
                (self.images_dir / item.image_filename).unlink(missing_ok=True)
                (self.images_dir / item.guides_filename).unlink(missing_ok=True)
                raise
        return FrameSaveResult(frame=frame_record, item=item)

    def list_formats(self) -> list[FormatRecord]:
        return self._read_formats()

    def get_format(self, format_id: str) -> FormatRecord:
        format_record = next((item for item in self._read_formats() if item.id == format_id), None)
        if format_record is None:
            raise HTTPException(status_code=404, detail="Formato não encontrado.")
        return format_record

    def create_format(self, payload: FormatInput) -> FormatRecord:
        now = datetime.now(UTC)
        record = FormatRecord(id=uuid.uuid4().hex, **payload.model_dump(), is_default=False, created_at=now, updated_at=now)
        with self.storage._lock:
            self._save_formats([*self._read_formats(), record])
        return record

    def update_format(self, format_id: str, payload: FormatUpdate) -> FormatRecord:
        with self.storage._lock:
            formats = self._read_formats()
            current = next((item for item in formats if item.id == format_id), None)
            if current is None:
                raise HTTPException(status_code=404, detail="Formato não encontrado.")
            values = current.model_dump(exclude={"id", "created_at", "updated_at", "is_default"})
            changes = payload.model_dump(exclude_unset=True)
            values.update(changes)
            if values["shape"] == "circular" and "height_mm" not in changes:
                values["height_mm"] = values["width_mm"]
            try:
                validated = FormatInput.model_validate(values)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            updated = FormatRecord(
                id=current.id,
                **validated.model_dump(),
                is_default=current.is_default,
                created_at=current.created_at,
                updated_at=datetime.now(UTC),
            )
            self._save_formats([updated if item.id == format_id else item for item in formats])
        return updated

    def delete_format(self, format_id: str) -> None:
        with self.storage._lock:
            formats = self._read_formats()
            record = next((item for item in formats if item.id == format_id), None)
            if record is None:
                raise HTTPException(status_code=404, detail="Formato não encontrado.")
            if record.is_default:
                raise HTTPException(status_code=409, detail="Os formatos padrão do sistema não podem ser excluídos.")
            # Preparações guardam uma cópia das medidas e do nome para preservar o histórico.
            self._save_formats([item for item in formats if item.id != format_id])

    @staticmethod
    def _draw_guides(image: Image.Image, format_record: FormatRecord) -> Image.Image:
        guide = image.copy()
        draw = ImageDraw.Draw(guide)
        width_px, height_px = guide.size
        cut_width = format_record.width_mm + 2 * format_record.bleed_mm
        cut_height = (format_record.height_mm or format_record.width_mm) + 2 * format_record.bleed_mm
        px_per_mm_x = width_px / cut_width
        px_per_mm_y = height_px / cut_height
        stroke = max(2, round(format_record.dpi / 150))

        def outline(inset_mm: float, color: str) -> None:
            left = round(inset_mm * px_per_mm_x)
            top = round(inset_mm * px_per_mm_y)
            right = width_px - left - 1
            bottom = height_px - top - 1
            box = (left, top, right, bottom)
            if format_record.shape == "circular":
                draw.ellipse(box, outline=color, width=stroke)
            else:
                draw.rectangle(box, outline=color, width=stroke)

        outline(1.0 / max(px_per_mm_x, px_per_mm_y), "#e5484d")
        outline(format_record.bleed_mm, "#f59e0b")
        outline(format_record.bleed_mm + format_record.safe_margin_mm, "#16a34a")
        return guide

    def _save_prepared_item(self, item: PreparedItem) -> None:
        path = self.items_dir / f"{item.id}.json"
        self.storage._write_json(path, item.model_dump(mode="json"))

    def list_items(self, project_id: str | None = None, art_id: str | None = None) -> list[PreparedItem]:
        items: list[PreparedItem] = []
        for path in self.items_dir.glob("*.json"):
            try:
                item = PreparedItem.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=500, detail="Não foi possível ler um resultado preparado.") from exc
            if project_id and item.project_id != project_id:
                continue
            if art_id and item.art_id != art_id:
                continue
            items.append(item)
        return sorted(items, key=lambda item: item.created_at, reverse=True)

    def delete_item(self, prepared_id: str) -> None:
        """Apaga uma preparação salva (metadados e imagens geradas)."""
        item_path = self.items_dir / f"{prepared_id}.json"
        with self.storage._lock:
            if not item_path.is_file():
                raise HTTPException(status_code=404, detail="Preparação não encontrada.")
            try:
                item = PreparedItem.model_validate_json(item_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=500, detail="Não foi possível ler a preparação.") from exc
            (self.images_dir / item.image_filename).unlink(missing_ok=True)
            (self.images_dir / item.guides_filename).unlink(missing_ok=True)
            item_path.unlink(missing_ok=True)

    def delete_all_items(self, project_id: str | None = None) -> int:
        """Apaga todas as preparações salvas, opcionalmente filtradas por projeto."""
        count = 0
        with self.storage._lock:
            for path in sorted(self.items_dir.glob("*.json")):
                try:
                    item = PreparedItem.model_validate_json(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if project_id and item.project_id != project_id:
                    continue
                (self.images_dir / item.image_filename).unlink(missing_ok=True)
                (self.images_dir / item.guides_filename).unlink(missing_ok=True)
                path.unlink(missing_ok=True)
                count += 1
        return count

    @staticmethod
    def _crop_is_filled(
        crop_left: float,
        crop_top: float,
        crop_width: int,
        crop_height: int,
        rotated_width: int,
        rotated_height: int,
        source_width: int,
        source_height: int,
        rotation_deg: float,
    ) -> bool:
        angle = math.radians(rotation_deg)
        cosine, sine = math.cos(angle), math.sin(angle)
        corners = (
            (crop_left, crop_top),
            (crop_left + crop_width, crop_top),
            (crop_left, crop_top + crop_height),
            (crop_left + crop_width, crop_top + crop_height),
        )
        for x, y in corners:
            relative_x = x - rotated_width / 2
            relative_y = y - rotated_height / 2
            source_x = cosine * relative_x + sine * relative_y
            source_y = -sine * relative_x + cosine * relative_y
            if abs(source_x) > source_width / 2 - 0.25 or abs(source_y) > source_height / 2 - 0.25:
                return False
        return True

    @staticmethod
    def _edge_extend_background(
        source: Image.Image,
        target_size: tuple[int, int],
        rotation_deg: float,
    ) -> Image.Image:
        """Cria um fundo contínuo e suave a partir das bordas da arte para preencher a sangria."""
        tw, th = target_size
        rgb = source.convert("RGB")
        if "A" in source.getbands():
            alpha = source.getchannel("A")
            opaque_bbox = alpha.point(lambda v: 255 if v > 32 else 0).getbbox()
            if opaque_bbox:
                rgb = rgb.crop(opaque_bbox)
        angle = math.radians(rotation_deg)
        cosine, sine = abs(math.cos(angle)), abs(math.sin(angle))
        sw, sh = rgb.size
        cover_scale = max((cosine * tw + sine * th) / max(1, sw), (sine * tw + cosine * th) / max(1, sh)) * 1.04
        fitted = rgb.resize((max(1, round(sw * cover_scale)), max(1, round(sh * cover_scale))), Image.Resampling.BILINEAR)
        rotated_bg = fitted.rotate(-rotation_deg, resample=Image.Resampling.BILINEAR, expand=True)
        left = max(0, (rotated_bg.width - tw) // 2)
        top = max(0, (rotated_bg.height - th) // 2)
        cropped = rotated_bg.crop((left, top, left + tw, top + th))
        if cropped.size != target_size:
            cropped = ImageOps.fit(cropped, target_size, method=Image.Resampling.BILINEAR)
        return cropped.filter(ImageFilter.GaussianBlur(radius=max(10, min(tw, th) // 28)))

    def _transform_image(
        self,
        source: Image.Image,
        target_size: tuple[int, int],
        frame: FrameTransform,
        bleed_fill: BleedFillMode = "neutral",
        sharpen: bool = False,
    ) -> tuple[Image.Image, FrameTransform, float, bool]:
        target_width, target_height = target_size
        source_width, source_height = source.size
        angle = math.radians(frame.rotation_deg)
        cosine, sine = abs(math.cos(angle)), abs(math.sin(angle))
        minimum_scale = max(
            (cosine * target_width + sine * target_height) / source_width,
            (sine * target_width + cosine * target_height) / source_height,
        )
        effective_scale = minimum_scale * frame.scale * 1.002
        resized_size = (max(1, round(source_width * effective_scale)), max(1, round(source_height * effective_scale)))
        resized = source.resize(resized_size, Image.Resampling.LANCZOS)
        rotated = resized.rotate(
            -frame.rotation_deg,
            resample=Image.Resampling.BICUBIC,
            expand=True,
            fillcolor=(0, 0, 0, 0),
        )
        delta_x = abs(rotated.width - target_width) / 2
        delta_y = abs(rotated.height - target_height) / 2
        left = (rotated.width - target_width) / 2 + frame.offset_x_norm * delta_x
        top = (rotated.height - target_height) / 2 + frame.offset_y_norm * delta_y
        has_exposed_area = not self._crop_is_filled(
            left, top, target_width, target_height, rotated.width, rotated.height,
            resized.width, resized.height, frame.rotation_deg,
        )

        # Exposed parts of the cut area use a neutral opaque fill or smooth edge extension.
        destination_x = round((target_width - rotated.width) / 2 - frame.offset_x_norm * delta_x)
        destination_y = round((target_height - rotated.height) / 2 - frame.offset_y_norm * delta_y)
        if bleed_fill == "edge_extend":
            prepared = self._edge_extend_background(source, target_size, frame.rotation_deg)
        else:
            prepared = Image.new("RGB", target_size, (250, 250, 248))
        if "A" in rotated.getbands():
            prepared.paste(rotated.convert("RGB"), (destination_x, destination_y), rotated.getchannel("A"))
        else:
            prepared.paste(rotated.convert("RGB"), (destination_x, destination_y))
        if sharpen:
            prepared = prepared.filter(ImageFilter.UnsharpMask(radius=1.0, percent=45, threshold=2))
        return prepared, frame, minimum_scale, has_exposed_area

    def _prepare_art(
        self,
        art,
        format_record: FormatRecord,
        project_id: str | None,
        frame: FrameTransform | None = None,
        bleed_fill: BleedFillMode = "neutral",
        sharpen: bool = False,
        auto_enhance: bool = False,
        enhance_model: str = "auto",
        sharpen_explicit: bool = False,
    ) -> PreparedItem:
        # Regra da nitidez: o upscale automático já aplica sharpen; a
        # preparação não reaplica no mesmo fluxo (evita halo), a menos que o
        # usuário tenha pedido nitidez explicitamente nesta requisição.
        # O sharpen manual do editor de enquadramento continua funcionando.
        safe_area, final_area, cut_area = calculate_format_geometry(format_record)
        frame = frame or FrameTransform()
        image_path = self.storage.original_path(art.filename)
        try:
            with Image.open(image_path) as source:
                source = ImageOps.exif_transpose(source)
                image = source.convert("RGBA")
                original_width, original_height = image.size
                ai_upscale_factor = 1
                if auto_enhance:
                    angle = math.radians(frame.rotation_deg)
                    cosine, sine = abs(math.cos(angle)), abs(math.sin(angle))
                    sw, sh = image.size
                    base_min_scale = max(
                        (cosine * cut_area.width_px + sine * cut_area.height_px) / max(1, sw),
                        (sine * cut_area.width_px + cosine * cut_area.height_px) / max(1, sh),
                    )
                    base_eff_dpi = format_record.dpi / max(base_min_scale * frame.scale, 1e-9)
                    if base_eff_dpi < format_record.dpi * 0.85 and max(sw, sh) <= 1200:
                        from app.services.enhancement import EnhancementService

                        needed_factor = format_record.dpi / max(base_eff_dpi, 1.0)
                        ai_scale = 4 if (needed_factor > 2.0 and max(sw, sh) <= 800) else 2
                        image, _engine, _model = EnhancementService(self.storage).upscale_image(
                            image,
                            ai_scale,
                            sharpen=True,
                            allow_download=True,
                            model=enhance_model,
                        )
                        ai_upscale_factor = ai_scale
                        if sharpen and not sharpen_explicit:
                            sharpen = False
                image, frame, minimum_scale, has_exposed_area = self._transform_image(
                    image,
                    (cut_area.width_px, cut_area.height_px),
                    frame,
                    bleed_fill=bleed_fill,
                    sharpen=sharpen,
                )
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Não foi possível preparar a arte {art.original_name}.") from exc

        item_id = uuid.uuid4().hex
        image_filename = f"{item_id}.png"
        guides_filename = f"{item_id}_guias.png"
        image_path_out = self.images_dir / image_filename
        guides_path_out = self.images_dir / guides_filename
        try:
            image.save(image_path_out, format="PNG", dpi=(format_record.dpi, format_record.dpi), optimize=True)
            self._draw_guides(image, format_record).save(guides_path_out, format="PNG", dpi=(format_record.dpi, format_record.dpi), optimize=True)
        except Exception:
            image_path_out.unlink(missing_ok=True)
            guides_path_out.unlink(missing_ok=True)
            raise

        effective_dpi = format_record.dpi / max(minimum_scale * frame.scale, 1e-9)
        # DPI honesto: o original mede o detalhe real; o da IA conta pixel
        # gerado. A recomendação/aviso usa o original, nunca o gerado.
        original_minimum_scale = max(
            cut_area.width_px / max(1, original_width),
            cut_area.height_px / max(1, original_height),
        )
        original_effective_dpi = format_record.dpi / max(original_minimum_scale * frame.scale, 1e-9)
        ai_effective_dpi = effective_dpi if ai_upscale_factor > 1 else original_effective_dpi
        low_resolution = original_effective_dpi < format_record.dpi
        if low_resolution and ai_upscale_factor > 1:
            warning = (
                f"Detalhe real de cerca de {original_effective_dpi:.0f} DPI; após a IA são "
                f"{ai_effective_dpi:.0f} DPI de pixels gerados (não é detalhe real). "
                f"O formato foi configurado para {format_record.dpi} DPI."
            )
        elif low_resolution:
            warning = (
                f"A ampliação reduz a resolução efetiva para cerca de {original_effective_dpi:.0f} DPI; "
                f"o formato foi configurado para {format_record.dpi} DPI."
            )
        else:
            warning = None
        if has_exposed_area:
            coverage_warning = (
                "Há áreas de sangria sem arte; as bordas foram estendidas automaticamente."
                if bleed_fill == "edge_extend"
                else "Há áreas de sangria sem arte; elas foram preenchidas com fundo neutro."
            )
        else:
            coverage_warning = None
        return PreparedItem(
            id=item_id,
            art_id=art.id,
            art_name=art.original_name,
            project_id=project_id,
            format_id=format_record.id,
            format_name=format_record.name,
            shape=format_record.shape,
            dpi=format_record.dpi,
            safe_area=safe_area,
            final_area=final_area,
            cut_area=cut_area,
            frame=frame,
            effective_dpi=effective_dpi,
            original_effective_dpi=original_effective_dpi,
            ai_effective_dpi=ai_effective_dpi,
            ai_upscale_factor=ai_upscale_factor,
            image_filename=image_filename,
            guides_filename=guides_filename,
            image_url=f"/api/preparation/media/{image_filename}?v={item_id}",
            guides_url=f"/api/preparation/media/{guides_filename}?v={item_id}",
            low_resolution=low_resolution,
            warning=warning,
            has_exposed_area=has_exposed_area,
            coverage_warning=coverage_warning,
            bleed_fill=bleed_fill,
            sharpen=sharpen,
            created_at=datetime.now(UTC),
        )

    def run(self, request: PreparationRun) -> list[PreparedItem]:
        if len(set(request.art_ids)) != len(request.art_ids):
            raise HTTPException(status_code=422, detail="A lista contém artes repetidas.")
        project = None
        if request.project_id:
            project, project_arts = self.storage.get_project(request.project_id)
            project_art_ids = {art.id for art in project_arts}
            if not set(request.art_ids).issubset(project_art_ids):
                raise HTTPException(status_code=422, detail="Todas as artes precisam estar vinculadas ao projeto informado.")
        format_id = request.format_id or (project.default_format if project else "button_44mm")
        format_record = self.get_format(format_id)
        arts_by_id = {art.id: art for art in self.storage.list_arts()}
        missing = set(request.art_ids) - arts_by_id.keys()
        if missing:
            raise HTTPException(status_code=404, detail="Uma ou mais artes não foram encontradas.")

        created: list[PreparedItem] = []
        saved: list[Path] = []
        try:
            from app.services.enhancement import EnhancementService

            enhancer = EnhancementService(self.storage)
            for art_id in request.art_ids:
                art_record = arts_by_id[art_id]
                saved_frame = self._find_frame(art_id, format_record.id, request.project_id)
                if saved_frame is not None:
                    transform = FrameTransform(
                        offset_x_norm=saved_frame.offset_x_norm,
                        offset_y_norm=saved_frame.offset_y_norm,
                        scale=saved_frame.scale,
                        rotation_deg=saved_frame.rotation_deg,
                    )
                    default_bleed = saved_frame.bleed_fill
                    default_sharpen = saved_frame.sharpen
                else:
                    transform, default_bleed, default_sharpen = enhancer.recommended_auto_frame(art_record, format_record)
                bleed_fill = request.bleed_fill if request.bleed_fill is not None else default_bleed
                sharpen = request.sharpen if request.sharpen is not None else default_sharpen
                item = self._prepare_art(
                    art_record,
                    format_record,
                    request.project_id,
                    transform,
                    bleed_fill=bleed_fill,
                    sharpen=sharpen,
                    auto_enhance=request.auto_enhance,
                    enhance_model=request.enhance_model,
                    sharpen_explicit=request.sharpen is not None,
                )
                created.append(item)
                saved.extend((self.images_dir / item.image_filename, self.images_dir / item.guides_filename))
            with self.storage._lock:
                for item in created:
                    self._save_prepared_item(item)
        except Exception:
            for path in saved:
                path.unlink(missing_ok=True)
            for item in created:
                (self.items_dir / f"{item.id}.json").unlink(missing_ok=True)
            raise
        return created

    def media_path(self, filename: str) -> Path:
        if Path(filename).name != filename or not filename.endswith((".png",)):
            raise HTTPException(status_code=404, detail="Imagem preparada não encontrada.")
        path = self.images_dir / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Imagem preparada não encontrada.")
        return path


def get_preparation_service(storage: DiskStorage = Depends(get_storage)) -> PreparationService:
    return PreparationService(storage)
