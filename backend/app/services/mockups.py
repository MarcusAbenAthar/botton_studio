from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Depends, HTTPException
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from app.schemas.mockups import MockupGenerate, MockupRecord
from app.schemas.preparation import FormatRecord, PreparationRun
from app.schemas.resources import ArtRecord
from app.services.preparation import PreparationService, get_preparation_service
from app.services.storage import DiskStorage, get_storage

STYLES = {
    "studio_pin_duo": {"name": "Estúdio duplo (com verso)", "background": (246, 247, 249), "surface": (205, 209, 211), "gloss": 36, "shadow": 108, "dome": 0.1},
    "studio_single": {"name": "Estúdio frontal", "background": (246, 247, 249), "surface": (205, 209, 211), "gloss": 40, "shadow": 112, "dome": 0.11},
    "matte_soft": {"name": "Fosco suave", "background": (246, 247, 249), "surface": (211, 211, 208), "gloss": 5, "shadow": 86, "dome": 0.075},
}
CANVAS_SIZE = (1100, 850)
MAX_PRODUCT_SIZE = (660, 600)

# Margem de cobertura (overscan/bleed) aplicada ao redor da bounding box da
# máscara antes de encaixar a arte. Garante bordas fechadas sem frestas quando
# a máscara possui antialiasing nas bordas.
ART_OVERSCAN = 0.03

MOCKUP_BASES_DIR = "mockup_bases"
TEMPLATE_FILE = "bottom_template.png"
# Camadas exportadas do Photoshop (PNGs de 4700 × 3300 px em storage/mockup_bases/).
# Sufixo "_4_Left.png"  -> referido como 0001_4_Left: máscara/área da face frontal.
# Sufixo "_4_Right.png" -> referido como 0004_4_Right: máscara/área da borda
# lateral externa do botton traseiro.
LAYER_4_LEFT_SUFFIX = "_4_Left.png"
LAYER_4_RIGHT_SUFFIX = "_4_Right.png"


class MockupService:
    """Gera mockups da preparação limpa e persiste imagens e metadados em arquivos locais."""

    def __init__(self, storage: DiskStorage, preparation: PreparationService):
        self.storage = storage
        self.preparation = preparation
        self.root = storage.root / "mockups"
        self.images_dir = self.root / "images"
        self.items_file = self.root / "mockups.json"
        self.styles_file = self.root / "styles.json"
        self.images_dir.mkdir(parents=True, exist_ok=True)
        with storage._lock:
            if not self.styles_file.exists():
                storage._write_json(self.styles_file, {**STYLES, "studio_clean": STYLES["studio_single"]})
            else:
                try:
                    saved = json.loads(self.styles_file.read_text(encoding="utf-8"))
                    if not isinstance(saved, dict):
                        raise ValueError("Os estilos precisam formar um objeto JSON.")
                    merged = dict(saved)
                    for key, defaults in STYLES.items():
                        old = saved.get(key, {})
                        merged[key] = {**defaults, **old} if isinstance(old, dict) else defaults
                    merged.setdefault("studio_clean", STYLES["studio_single"])
                    if merged != saved:
                        storage._write_json(self.styles_file, merged)
                except (OSError, json.JSONDecodeError, ValueError):
                    pass
            if not self.items_file.exists():
                storage._write_json(self.items_file, [])

    def _read_items(self) -> list[MockupRecord]:
        try:
            raw = json.loads(self.items_file.read_text(encoding="utf-8"))
            return [MockupRecord.model_validate(item) for item in raw]
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler os mockups salvos.") from exc

    def _save_items(self, items: list[MockupRecord]) -> None:
        self.storage._write_json(self.items_file, [item.model_dump(mode="json") for item in items])

    def _read_styles(self) -> dict[str, dict]:
        try:
            styles = json.loads(self.styles_file.read_text(encoding="utf-8"))
            for key in STYLES:
                if not all(field in styles[key] for field in ("name", "background", "surface", "gloss", "shadow", "dome")):
                    raise ValueError("Preset incompleto")
            return styles
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="Não foi possível ler os estilos de mockup.") from exc

    def list_items(self, project_id: str | None = None, art_id: str | None = None) -> list[MockupRecord]:
        items = self._read_items()
        if project_id:
            items = [item for item in items if item.project_id == project_id]
        if art_id:
            items = [item for item in items if item.art_id == art_id]
        return sorted(items, key=lambda item: item.created_at, reverse=True)

    def _source_artwork(self, art: ArtRecord, fmt: FormatRecord, project_id: str | None) -> Image.Image:
        candidates = [item for item in self.preparation.list_items(art_id=art.id) if item.format_id == fmt.id]
        prepared = next((item for item in candidates if item.project_id == project_id), None) if project_id else (candidates[0] if candidates else None)
        if prepared is None:
            prepared = self.preparation.run(PreparationRun(art_ids=[art.id], format_id=fmt.id, project_id=project_id))[0]
        try:
            with Image.open(self.preparation.media_path(prepared.image_filename)) as image:
                image.load()
                return image.convert("RGBA")
        except OSError as exc:
            raise HTTPException(status_code=422, detail="Não foi possível abrir a imagem preparada para o mockup.") from exc

    @staticmethod
    def _final_face(cut_art: Image.Image, fmt: FormatRecord) -> Image.Image:
        """Recorta a área final central da PNG, mantendo a sangria fora da face."""
        width_mm = fmt.width_mm
        height_mm = fmt.height_mm or width_mm
        cut_width = width_mm + 2 * fmt.bleed_mm
        cut_height = height_mm + 2 * fmt.bleed_mm
        left = round(fmt.bleed_mm / cut_width * cut_art.width)
        top = round(fmt.bleed_mm / cut_height * cut_art.height)
        right = left + round(width_mm / cut_width * cut_art.width)
        bottom = top + round(height_mm / cut_height * cut_art.height)
        return cut_art.crop((left, top, right, bottom))

    @staticmethod
    def _product_size(fmt: FormatRecord) -> tuple[int, int]:
        if fmt.shape == "circular":
            diameter = MAX_PRODUCT_SIZE[1]
            return diameter, diameter
        height_mm = fmt.height_mm or fmt.width_mm
        ratio = fmt.width_mm / height_mm
        max_width, max_height = MAX_PRODUCT_SIZE
        if ratio >= max_width / max_height:
            return max_width, max(1, round(max_width / ratio))
        return max(1, round(max_height * ratio)), max_height

    @staticmethod
    def _mask(size: tuple[int, int], box: tuple[float, float, float, float], rounded: bool = False) -> Image.Image:
        """Desenha uma máscara antialias contida no retângulo informado."""
        factor = 3
        large = Image.new("L", (size[0] * factor, size[1] * factor), 0)
        draw = ImageDraw.Draw(large)
        coords = tuple(round(value * factor) for value in box)
        if rounded:
            radius = max(2, round(min(coords[2] - coords[0], coords[3] - coords[1]) * 0.08))
            draw.rounded_rectangle(coords, radius=radius, fill=255)
        else:
            draw.ellipse(coords, fill=255)
        return large.resize(size, Image.Resampling.LANCZOS)

    @staticmethod
    def _apply_vignette(image: Image.Image, strength: float = 0.10) -> Image.Image:
        """Aplica sombreamento suave nas bordas (vignette) preservando o centro."""
        w, h = image.size
        cx, cy = w / 2, h / 2
        max_r = (cx * cx + cy * cy) ** 0.5
        mask = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(mask)
        steps = 40
        for i in range(steps, 0, -1):
            r = max_r * i / steps
            val = int(255 * (1.0 - strength * (1.0 - i / steps) ** 2))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=val)
        mask = mask.filter(ImageFilter.GaussianBlur(max(4, min(w, h) // 40)))
        r, g, b, a = image.split()
        r = ImageChops.multiply(r, mask)
        g = ImageChops.multiply(g, mask)
        b = ImageChops.multiply(b, mask)
        return Image.merge("RGBA", (r, g, b, a))

    @staticmethod
    def _lit_face(face: Image.Image, base: Image.Image, box: tuple[int, int, int, int], style: str) -> Image.Image:
        size = (box[2] - box[0], box[3] - box[1])
        art = ImageOps.fit(face.convert("RGB"), size, method=Image.Resampling.LANCZOS)
        lighting = base.convert("L").crop(box).filter(ImageFilter.GaussianBlur(max(12, size[0] // 10)))
        lighting = lighting.point(lambda value: max(190, min(255, round(value * 1.16))))
        light_rgb = Image.merge("RGB", (lighting, lighting, lighting))
        matte = style == "matte_soft"
        art = Image.blend(art, ImageChops.multiply(art, light_rgb), 0.28 if matte else 0.4)
        brightness = {"studio_pin_duo": 1.0, "studio_single": 1.03, "matte_soft": 0.97}.get(style, 1.0)
        if brightness != 1.0:
            art = ImageEnhance.Brightness(art).enhance(brightness)
        return ImageEnhance.Contrast(art).enhance(0.98 if matte else 1.02).convert("RGBA")

    def _bases_dir(self) -> Path:
        return self.storage.root / MOCKUP_BASES_DIR

    def _layer_path(self, suffix: str) -> Path | None:
        """Localiza uma camada exportada pelo sufixo do nome do arquivo."""
        matches = sorted(self._bases_dir().glob(f"*{suffix}"))
        return matches[0] if matches else None

    @staticmethod
    def _contain_geometry(src_size: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int]]:
        """Tamanho e deslocamento da foto contida no canvas (mesma geometria do template)."""
        scale = min(CANVAS_SIZE[0] / src_size[0], CANVAS_SIZE[1] / src_size[1])
        photo_size = (max(1, round(src_size[0] * scale)), max(1, round(src_size[1] * scale)))
        offset = ((CANVAS_SIZE[0] - photo_size[0]) // 2, (CANVAS_SIZE[1] - photo_size[1]) // 2)
        return photo_size, offset

    def _canvas_mask(self, layer_path: Path) -> Image.Image:
        """Máscara alfa da camada exportada reapontada para o espaço do canvas (1100 × 850)."""
        with Image.open(layer_path) as source:
            alpha = source.convert("RGBA").split()[3]
        photo_size, offset = self._contain_geometry(alpha.size)
        mask = alpha.resize(photo_size, Image.Resampling.LANCZOS)
        canvas_mask = Image.new("L", CANVAS_SIZE, 0)
        canvas_mask.paste(mask, offset)
        return canvas_mask

    @staticmethod
    def _expand_bbox(bbox: tuple[int, int, int, int], canvas_size: tuple[int, int], overscan: float = ART_OVERSCAN) -> tuple[int, int, int, int]:
        """Expande a bounding box por uma margem de cobertura (overscan), limitada ao canvas."""
        x0, y0, x1, y1 = bbox
        cx, cy = canvas_size
        pad_x = max(1, round((x1 - x0) * overscan))
        pad_y = max(1, round((y1 - y0) * overscan))
        return (
            max(0, x0 - pad_x),
            max(0, y0 - pad_y),
            min(cx, x1 + pad_x),
            min(cy, y1 + pad_y),
        )

    @staticmethod
    def _border_dominant_color(image: Image.Image, sample: int = 12) -> tuple[int, int, int]:
        """Calcula a cor média das bordas da imagem para auto-fill de sobras.

        Se as bordas são predominantemente brancas/fundo vazio, usa a cor média
        dos pixels não-brancos da imagem inteira para evitar preencher com branco.
        """
        w, h = image.size
        step = max(1, min(w, h) // 20)
        border_pixels: list[tuple[int, int, int]] = []
        for x in range(0, w, step):
            border_pixels.append(image.getpixel((x, 0))[:3])
            border_pixels.append(image.getpixel((x, h - 1))[:3])
        for y in range(0, h, step):
            border_pixels.append(image.getpixel((0, y))[:3])
            border_pixels.append(image.getpixel((w - 1, y))[:3])
        if not border_pixels:
            return (255, 255, 255)
        n = len(border_pixels)
        avg = (
            sum(p[0] for p in border_pixels) // n,
            sum(p[1] for p in border_pixels) // n,
            sum(p[2] for p in border_pixels) // n,
        )
        # Se a borda é quase branca (fundo vazio/recorte), usa cor média não-branca.
        if avg[0] > 240 and avg[1] > 240 and avg[2] > 240:
            content: list[tuple[int, int, int]] = []
            for yy in range(0, h, max(1, h // 30)):
                for xx in range(0, w, max(1, w // 30)):
                    p = image.getpixel((xx, yy))[:3]
                    if not (p[0] > 240 and p[1] > 240 and p[2] > 240):
                        content.append(p)
            if content:
                cn = len(content)
                return (
                    sum(p[0] for p in content) // cn,
                    sum(p[1] for p in content) // cn,
                    sum(p[2] for p in content) // cn,
                )
        return avg

    @staticmethod
    def _auto_fill_art(art: Image.Image, fill_color: tuple[int, int, int]) -> Image.Image:
        """Preenche áreas vazias (transparentes ou fundo branco conectado às bordas) com a cor dominante.

        Usa operações vetorizadas do Pillow e flood-fill em máscara reduzida nas bordas
        para manter alta performance sem substituir áreas brancas internas da ilustração.
        """
        rgba = art.convert("RGBA")
        r, g, b, a = rgba.split()
        alpha_empty = a.point(lambda v: 255 if v < 128 else 0)

        white_r = r.point(lambda v: 255 if v > 245 else 0)
        white_g = g.point(lambda v: 255 if v > 245 else 0)
        white_b = b.point(lambda v: 255 if v > 245 else 0)
        white_mask = ImageChops.darker(ImageChops.darker(white_r, white_g), white_b)

        # Identifica regiões brancas conectadas às bordas usando uma máscara reduzida com moldura de 1 px.
        max_side = 96
        w, h = rgba.size
        scale = min(1.0, max_side / max(w, h))
        sw, sh = max(1, round(w * scale)), max(1, round(h * scale))
        small_white = white_mask.resize((sw, sh), Image.Resampling.NEAREST)
        padded = Image.new("L", (sw + 2, sh + 2), 255)
        padded.paste(small_white, (1, 1))
        ImageDraw.floodfill(padded, (0, 0), 128, thresh=10)
        border_connected_small = padded.crop((1, 1, sw + 1, sh + 1)).point(lambda v: 255 if v == 128 else 0)
        border_connected = border_connected_small.resize((w, h), Image.Resampling.BILINEAR).point(lambda v: 255 if v > 64 else 0)
        edge_white = ImageChops.darker(white_mask, border_connected)

        empty = ImageChops.lighter(alpha_empty, edge_white)
        fill = Image.new("RGBA", rgba.size, (*fill_color, 255))
        return Image.composite(fill, rgba, empty)

    def _art_layer(self, cut_art: Image.Image, canvas_mask: Image.Image, base: Image.Image, style: str) -> Image.Image:
        """Encaixa a arte dentro da máscara, com iluminação derivada da foto de base.

        Usa modo cover (preenchimento total) com margem de cobertura (overscan)
        ao redor da bounding box da máscara, garantindo que a arte cubra toda a
        área visível sem deixar faixas ou bordas vazias, mesmo quando a máscara
        possui antialiasing nas bordas.
        """
        bbox = canvas_mask.getbbox()
        if not bbox:
            return Image.new("RGBA", CANVAS_SIZE, (0, 0, 0, 0))
        cover_box = self._expand_bbox(bbox, CANVAS_SIZE, ART_OVERSCAN)
        size = (cover_box[2] - cover_box[0], cover_box[3] - cover_box[1])
        art_source = cut_art.convert("RGBA")
        # Auto-fill inteligente: preenche sobras brancas/transparentes nas laterais
        # da arte original (ex.: personagem recortado sobre fundo branco) com a cor
        # dominante das bordas da própria arte, ANTES do redimensionamento cover.
        fill_color = self._border_dominant_color(art_source)
        art_source = self._auto_fill_art(art_source, fill_color)
        art = ImageOps.fit(art_source, size, method=Image.Resampling.LANCZOS)
        art = self._apply_vignette(art, strength=0.10)
        art = self._lit_face(art, base, cover_box, style)
        layer = Image.new("RGBA", CANVAS_SIZE, (0, 0, 0, 0))
        layer.alpha_composite(art.convert("RGBA"), cover_box[:2])
        # Máscara de corte nítida: onde a máscara original tem qualquer alpha > 0,
        # a arte fica totalmente opaca (255). Isso elimina faixas vazias/desbotadas
        # causadas pelo antialiasing parcial nas bordas da máscara exportada.
        sharp_mask = canvas_mask.point(lambda value: 255 if value > 0 else 0)
        layer.putalpha(sharp_mask)
        return layer

    def _render_exported(self, cut_art: Image.Image, fmt: FormatRecord, style: str) -> Image.Image:
        """Composição a partir dos PNGs exportados do mockup (máscaras precisas).

        A foto do template (base, anel, miolo, reflexão, sombra e verso) permanece
        como cena de fundo; a arte entra somente dentro da máscara da face frontal
        (`0001_4_Left`) e da máscara da borda lateral externa do verso
        (`0004_4_Right`), sem invadir anel, miolo nem alfinete. A camada do verso
        é composta antes da frontal para respeitar a oclusão.
        """
        bases = self._bases_dir()
        with Image.open(bases / TEMPLATE_FILE) as source:
            photo = ImageOps.contain(source.convert("RGB"), CANVAS_SIZE, Image.Resampling.LANCZOS)
            corner = source.convert("RGB").getpixel((0, 0))
        base = Image.new("RGB", CANVAS_SIZE, corner)
        base.paste(photo, ((CANVAS_SIZE[0] - photo.width) // 2, (CANVAS_SIZE[1] - photo.height) // 2))
        output = base.convert("RGBA")

        side_mask = self._canvas_mask(self._layer_path(LAYER_4_RIGHT_SUFFIX))
        face_mask = self._canvas_mask(self._layer_path(LAYER_4_LEFT_SUFFIX))

        output = Image.alpha_composite(output, self._art_layer(cut_art, side_mask, base, style))
        output = Image.alpha_composite(output, self._art_layer(cut_art, face_mask, base, style))
        return output.convert("RGB")

    def _render_template(self, base: Image.Image, cut_art: Image.Image, fmt: FormatRecord, style: str) -> Image.Image:
        width, height = base.size
        output = base.convert("RGBA")

        # Máscaras fixas calibradas para a foto bottom_template.png.
        front_side = (0.278 * width, 0.337 * height, 0.626 * width, 0.738 * height)

        # 1. Face frontal: arte preenche TODO o círculo da frente (até a borda),
        #    sem deixar faixa branca sobrando entre a arte e o contorno do botton.
        #    (Não mexer nesta parte.)
        side_box = tuple(round(value) for value in front_side)
        side_w = side_box[2] - side_box[0]
        side_h = side_box[3] - side_box[1]
        side = self._final_face(cut_art, fmt)
        side = ImageOps.fit(side.convert("RGBA"), (side_w, side_h), method=Image.Resampling.LANCZOS)
        side = self._apply_vignette(side, strength=0.10)
        side = self._lit_face(side, base, side_box, style)

        side_layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
        side_layer.alpha_composite(side, side_box[:2])
        side_layer.putalpha(self._mask(base.size, front_side))
        output = Image.alpha_composite(output, side_layer)

        # Verso do botton permanece 100% intacto do template (sem arte sobreposta).

        return output.convert("RGB")

    def _render_fallback(self, cut_art: Image.Image, fmt: FormatRecord, style: str) -> Image.Image:
        """Composição simples e previsível para testes sem template ou formato não circular."""
        preset = self._read_styles()[style]
        canvas = Image.new("RGBA", CANVAS_SIZE, (*preset["background"], 255))
        product_size = self._product_size(fmt)
        margin = max(10, round(min(product_size) * 0.025))
        size = (product_size[0] + 2 * margin, product_size[1] + 2 * margin)
        x, y = (CANVAS_SIZE[0] - size[0]) // 2, (CANVAS_SIZE[1] - size[1]) // 2
        mask = self._mask(CANVAS_SIZE, (x, y, x + size[0], y + size[1]), fmt.shape != "circular")
        product = ImageOps.fit(cut_art.convert("RGBA"), size, method=Image.Resampling.LANCZOS)
        product = ImageEnhance.Brightness(product).enhance({"studio_pin_duo": 1.0, "studio_single": 1.025, "matte_soft": 0.97}[style])
        layer = Image.new("RGBA", CANVAS_SIZE, (0, 0, 0, 0))
        layer.alpha_composite(product, (x, y))
        layer.putalpha(mask)
        return Image.alpha_composite(canvas, layer).convert("RGB")

    def _render(self, cut_art: Image.Image, fmt: FormatRecord, style: str) -> Image.Image:
        self._read_styles()[style]
        bases = self._bases_dir()
        template_path = bases / TEMPLATE_FILE
        left_path = self._layer_path(LAYER_4_LEFT_SUFFIX)
        right_path = self._layer_path(LAYER_4_RIGHT_SUFFIX)

        # 1. Composição precisa com os PNGs exportados (máscaras de face e borda lateral).
        if (
            fmt.shape == "circular"
            and left_path is not None
            and right_path is not None
            and template_path.is_file()
        ):
            try:
                return self._render_exported(cut_art, fmt, style)
            except (OSError, ValueError):
                pass

        # 2. Fallback para o template fotográfico com máscara fixa da face.
        if fmt.shape == "circular" and template_path.is_file():
            try:
                with Image.open(template_path) as source:
                    photo = ImageOps.contain(source.convert("RGB"), CANVAS_SIZE, method=Image.Resampling.LANCZOS)
                    base = Image.new("RGB", CANVAS_SIZE, source.convert("RGB").getpixel((0, 0)))
                    base.paste(photo, ((CANVAS_SIZE[0] - photo.width) // 2, (CANVAS_SIZE[1] - photo.height) // 2))
                return self._render_template(base, cut_art, fmt, style)
            except (OSError, ValueError):
                pass

        # 3. Composição simples e previsível (formatos não circulares ou sem template).
        return self._render_fallback(cut_art, fmt, style)

    def generate(self, payload: MockupGenerate) -> list[MockupRecord]:
        if len(set(payload.art_ids)) != len(payload.art_ids):
            raise HTTPException(status_code=422, detail="A lista contém artes repetidas.")
        project = None
        project_arts = []
        if payload.project_id:
            project, project_arts = self.storage.get_project(payload.project_id)
        fmt = self.preparation.get_format(payload.format_id) if payload.format_id else None
        if fmt is None:
            fmt = self.preparation.get_format(project.default_format if project else "button_44mm")
        arts = {art.id: art for art in self.storage.list_arts()}
        if any(art_id not in arts for art_id in payload.art_ids):
            raise HTTPException(status_code=404, detail="Uma ou mais artes não foram encontradas.")
        if project and not set(payload.art_ids).issubset({art.id for art in project_arts}):
            raise HTTPException(status_code=422, detail="Todas as artes precisam estar vinculadas ao projeto informado.")

        height_mm = fmt.height_mm or fmt.width_mm
        width_px, height_px = self._product_size(fmt)
        created: list[MockupRecord] = []
        written: list[Path] = []
        try:
            for art_id in payload.art_ids:
                artwork = self._source_artwork(arts[art_id], fmt, payload.project_id)
                image = self._render(artwork, fmt, payload.style)
                mockup_id = uuid.uuid4().hex
                filename = f"{mockup_id}.webp"
                image_path = self.images_dir / filename
                image.save(image_path, format="WEBP", quality=94, method=6)
                written.append(image_path)
                created.append(MockupRecord(
                    id=mockup_id, art_id=art_id, art_name=arts[art_id].original_name,
                    format_id=fmt.id, format_name=fmt.name, project_id=payload.project_id,
                    style=payload.style, shape=fmt.shape, width_mm=fmt.width_mm,
                    height_mm=height_mm, width_px=width_px, height_px=height_px,
                    canvas_width_px=CANVAS_SIZE[0], canvas_height_px=CANVAS_SIZE[1],
                    image_filename=filename, image_url=f"/api/mockups/media/{filename}?v={mockup_id}",
                    created_at=datetime.now(UTC),
                ))
            with self.storage._lock:
                self._save_items([*self._read_items(), *created])
        except Exception:
            for path in written:
                path.unlink(missing_ok=True)
            raise
        return created

    def media_path(self, filename: str) -> Path:
        if Path(filename).name != filename or not filename.endswith(".webp"):
            raise HTTPException(status_code=404, detail="Mockup não encontrado.")
        path = self.images_dir / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Mockup não encontrado.")
        return path

    def delete_item(self, mockup_id: str) -> None:
        """Apaga um mockup salvo (metadados e imagem gerada)."""
        with self.storage._lock:
            items = self._read_items()
            item = next((i for i in items if i.id == mockup_id), None)
            if item is None:
                raise HTTPException(status_code=404, detail="Mockup não encontrado.")
            (self.images_dir / item.image_filename).unlink(missing_ok=True)
            items = [i for i in items if i.id != mockup_id]
            self._save_items(items)

    def delete_all_mockups(self) -> int:
        """Apaga todos os mockups salvos (metadados e imagens)."""
        count = 0
        if self.images_dir.is_dir():
            for image_file in self.images_dir.glob("*.webp"):
                image_file.unlink(missing_ok=True)
                count += 1
        with self.storage._lock:
            if self.items_file.exists():
                self.items_file.unlink(missing_ok=True)
            if self.styles_file.exists():
                self.styles_file.unlink(missing_ok=True)
            self._save_items([])
        return count


def get_mockup_service(
    storage: DiskStorage = Depends(get_storage),
    preparation: PreparationService = Depends(get_preparation_service),
) -> MockupService:
    return MockupService(storage, preparation)
