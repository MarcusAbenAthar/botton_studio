import json
import math
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, HTTPException
from PIL import Image, ImageDraw

from app.schemas.preparation import PreparedItem
from app.schemas.sheets import SheetGenerate, SheetPage, SheetRecord
from app.services.preparation import PreparationService, get_preparation_service
from app.services.storage import DiskStorage, get_storage

PAPER_MM = {"A4": (210.0, 297.0), "A5": (148.0, 210.0)}


class SheetService:
    def __init__(self, storage: DiskStorage, preparation: PreparationService):
        self.storage = storage
        self.preparation = preparation
        self.root = storage.root / "sheets"
        self.images = self.root / "images"
        self.records_file = self.root / "sheets.json"
        self.images.mkdir(parents=True, exist_ok=True)
        self.root.mkdir(parents=True, exist_ok=True)
        if not self.records_file.exists():
            self._write([])

    def _read(self) -> list[SheetRecord]:
        try:
            return [SheetRecord.model_validate(x) for x in json.loads(self.records_file.read_text(encoding="utf-8"))]
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler as cartelas salvas.") from exc

    def _write(self, records: list[SheetRecord]) -> None:
        self.storage._write_json(self.records_file, [x.model_dump(mode="json") for x in records])

    def list_items(self, project_id: str | None = None) -> list[SheetRecord]:
        items = self._read()
        return sorted((x for x in items if project_id is None or x.project_id == project_id), key=lambda x: x.created_at, reverse=True)

    def media_path(self, filename: str) -> Path:
        if Path(filename).name != filename or not filename.endswith(".png"):
            raise HTTPException(status_code=404, detail="Arquivo de cartela não encontrado.")
        path = self.images / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Arquivo de cartela não encontrado.")
        return path

    @staticmethod
    def _paper(payload: SheetGenerate) -> tuple[float, float]:
        width, height = PAPER_MM[payload.paper_size]
        return (width, height) if payload.orientation == "portrait" else (height, width)

    @staticmethod
    def _place_page(items: list[dict], width_mm: float, height_mm: float, margin: float, gap: float, rotation: str) -> tuple[list[dict], list[dict]]:
        """Shelf packer: lays out exact-size cut rectangles without overlap."""
        placed: list[dict] = []
        remaining: list[dict] = []
        x = y = margin
        row_height = 0.0
        page_bottom = height_mm - margin
        right_edge = width_mm - margin
        for item in items:
            w, h = item["width_mm"], item["height_mm"]
            candidates = []
            if rotation != "only":
                candidates.append((w, h, False))
            if rotation != "none" and abs(w - h) > 1e-6:
                candidates.append((h, w, True))
            if not candidates:
                candidates.append((w, h, False))
            choice = next((c for c in candidates if c[0] <= right_edge - x + 1e-6 and c[1] <= page_bottom - y + 1e-6), None)
            if choice is None:
                if x > margin and y + row_height + gap < page_bottom:
                    y += row_height + gap
                    x, row_height = margin, 0.0
                    choice = next((c for c in candidates if c[0] <= right_edge - x + 1e-6 and c[1] <= page_bottom - y + 1e-6), None)
            if choice is None:
                remaining.append(item)
                continue
            pw, ph, turned = choice
            placed.append({**item, "x_mm": x, "y_mm": y, "placed_width_mm": pw, "placed_height_mm": ph, "rotated": turned})
            x += pw + gap
            row_height = max(row_height, ph)
        return placed, remaining

    @classmethod
    def _place_best_page(cls, items: list[dict], width_mm: float, height_mm: float, margin: float, gap: float, auto_rotate: bool) -> tuple[list[dict], list[dict]]:
        normal = cls._place_page(items, width_mm, height_mm, margin, gap, "none")
        if not auto_rotate:
            return normal
        rotated = cls._place_page(items, width_mm, height_mm, margin, gap, "only")
        if len(rotated[0]) > len(normal[0]):
            return rotated
        if len(rotated[0]) == len(normal[0]):
            mixed = cls._place_page(items, width_mm, height_mm, margin, gap, "allow")
            if len(mixed[0]) > len(normal[0]):
                return mixed
        return normal

    def generate(self, payload: SheetGenerate) -> SheetRecord:
        orientation = payload.orientation
        margin_mm = payload.margin_mm
        gap_mm = payload.gap_mm
        dpi = payload.dpi
        show_cut_guides = payload.show_cut_guides
        auto_rotate_fit = payload.auto_rotate_fit
        fill_mode = payload.fill_mode

        if payload.project_id:
            self.storage.get_project(payload.project_id)
        all_prepared = {item.id: item for item in self.preparation.list_items(project_id=payload.project_id)}
        all_prepared.update({item.id: item for item in self.preparation.list_items()})
        selected: list[tuple[PreparedItem, int]] = []
        for entry in payload.items:
            item = all_prepared.get(entry.prepared_id)
            if item is None:
                raise HTTPException(status_code=404, detail="Uma preparação selecionada não foi encontrada.")
            if payload.project_id and item.project_id not in (None, payload.project_id):
                raise HTTPException(status_code=422, detail="A preparação selecionada pertence a outro projeto.")
            selected.append((item, entry.quantity))

        page_w_mm, page_h_mm = self._paper(payload)
        usable_w, usable_h = page_w_mm - 2 * margin_mm, page_h_mm - 2 * margin_mm
        if usable_w <= 0 or usable_h <= 0:
            raise HTTPException(status_code=422, detail="A margem externa é grande demais para o papel escolhido.")
        source_items: list[dict] = []
        for item, quantity in selected:
            if item.cut_area.width_mm > usable_w or item.cut_area.height_mm > usable_h:
                if not auto_rotate_fit or item.cut_area.height_mm > usable_w or item.cut_area.width_mm > usable_h:
                    raise HTTPException(status_code=422, detail=f"A peça {item.art_name} não cabe na folha com o formato escolhido.")
            image_path = self.preparation.media_path(item.image_filename)
            try:
                with Image.open(image_path) as im:
                    im.load()
                    image = im.convert("RGBA")
            except OSError as exc:
                raise HTTPException(status_code=422, detail="Não foi possível abrir uma imagem preparada selecionada.") from exc
            source_items.append({"prepared": item, "image": image, "width_mm": item.cut_area.width_mm, "height_mm": item.cut_area.height_mm, "quantity": quantity})

        if fill_mode == "manual":
            total_requested = sum(source["quantity"] for source in source_items)
            if total_requested > 10000:
                raise HTTPException(status_code=422, detail="A quantidade total solicitada excede o limite seguro de peças por cartela.")
            copies_to_place = [
                {k: v for k, v in source.items() if k != "quantity"}
                for source in source_items
                for _ in range(source["quantity"])
            ]
        else:
            # Repetições em rodízio mantêm a distribuição equilibrada entre as artes e preenchem a folha.
            if sum(math.ceil((usable_w * usable_h) / (x["width_mm"] * x["height_mm"])) for x in source_items) > 10000:
                raise HTTPException(status_code=422, detail="O preenchimento automático excederia o limite seguro de peças por folha.")
            candidates = []
            for _ in range(10000 // len(source_items) + 1):
                for source in source_items:
                    candidates.append({k: v for k, v in source.items() if k != "quantity"})
            copies_to_place, _ = self._place_best_page(candidates, page_w_mm, page_h_mm, margin_mm, gap_mm, auto_rotate_fit)
        if not copies_to_place:
            raise HTTPException(status_code=422, detail="Nenhuma peça coube na folha selecionada.")

        pages: list[list[dict]] = []
        pending = copies_to_place
        capacity = 0
        while pending:
            placed, remaining = self._place_best_page(pending, page_w_mm, page_h_mm, margin_mm, gap_mm, auto_rotate_fit)
            if not placed:
                raise HTTPException(status_code=422, detail="Não foi possível posicionar as peças na folha.")
            pages.append(placed)
            capacity = max(capacity, len(placed))
            pending = remaining
        sheet_id = uuid.uuid4().hex
        page_records: list[SheetPage] = []
        written: list[Path] = []
        page_w_px = round(page_w_mm / 25.4 * dpi)
        page_h_px = round(page_h_mm / 25.4 * dpi)
        try:
            for page_no, placements in enumerate(pages, start=1):
                canvas = Image.new("RGB", (page_w_px, page_h_px), "#FFFFFF")
                draw = ImageDraw.Draw(canvas)
                for slot in placements:
                    art = slot["image"]
                    width_px = round(slot["placed_width_mm"] / 25.4 * dpi)
                    height_px = round(slot["placed_height_mm"] / 25.4 * dpi)
                    if slot["rotated"]:
                        art = art.rotate(90, expand=True)
                    art = art.resize((width_px, height_px), Image.Resampling.LANCZOS)
                    left = round(slot["x_mm"] / 25.4 * dpi)
                    top = round(slot["y_mm"] / 25.4 * dpi)
                    canvas.paste(art.convert("RGB"), (left, top), art.getchannel("A"))
                    if show_cut_guides:
                        draw.rectangle((left, top, left + width_px - 1, top + height_px - 1), outline="#68736f", width=max(1, round(dpi / 300)))
                filename = f"{sheet_id}_{page_no:03}.png"
                path = self.images / filename
                canvas.save(path, format="PNG", dpi=(dpi, dpi), optimize=True)
                written.append(path)
                page_records.append(SheetPage(page_number=page_no, filename=filename, image_url=f"/api/sheets/media/{filename}?v={sheet_id}", width_mm=page_w_mm, height_mm=page_h_mm, width_px=page_w_px, height_px=page_h_px, piece_count=len(placements)))
        except Exception:
            for path in written:
                path.unlink(missing_ok=True)
            raise

        total_pieces = sum(len(page) for page in pages)
        record = SheetRecord(id=sheet_id, project_id=payload.project_id, paper_size=payload.paper_size, orientation=orientation, fill_mode=fill_mode, dpi=dpi, margin_mm=margin_mm, gap_mm=gap_mm, show_cut_guides=show_cut_guides, auto_rotate_fit=auto_rotate_fit, capacity_per_page=capacity, total_pieces=total_pieces, total_pages=len(pages), pages=page_records, created_at=datetime.now(UTC))
        with self.storage._lock:
            records = self._read()
            self._write([record, *records])
        return record


def get_sheet_service(
    storage: DiskStorage = Depends(get_storage),
    preparation: PreparationService = Depends(get_preparation_service),
) -> SheetService:
    return SheetService(storage, preparation)
