from __future__ import annotations

import io
import math
import threading
import warnings
from pathlib import Path

import httpx
import numpy as np
from fastapi import Depends, HTTPException
from PIL import Image, ImageFilter, ImageOps

from app.core.config import settings
from app.schemas.preparation import (
    FormatRecord,
    FrameTransform,
    SmartCropPreset,
    SmartCropResponse,
)
from app.schemas.resources import ArtEnhanceRequest, ArtEnhanceResult, ArtRecord, EnhanceStatusResponse
from app.services.geometry import calculate_format_geometry
from app.services.storage import DiskStorage, get_storage

MODEL_FILENAME = "RealESRGAN_x4plus_anime_6B.onnx"
MODEL_URL = "https://huggingface.co/julienkay/Real-ESRGAN-onnx/resolve/main/onnx/RealESRGAN_x4plus_anime_6B.onnx"
MAX_AI_INPUT_SIDE = 1600
MAX_AI_OUTPUT_SIDE = 4096
TILE_SIZE = 192
TILE_PAD = 16

_SESSION_LOCK = threading.Lock()
_CACHED_SESSIONS: dict[Path, object] = {}


def _onnx_available() -> bool:
    try:
        import onnxruntime  # noqa: F401
        return True
    except ImportError:
        return False


class EnhancementService:
    """Super-resolução local com Real-ESRGAN (ONNX) e cálculo de recortes inteligentes."""

    def __init__(self, storage: DiskStorage):
        self.storage = storage

    def _candidate_model_paths(self) -> tuple[Path, ...]:
        primary = self.storage.root / "models" / MODEL_FILENAME
        fallback = settings.storage_dir / "models" / MODEL_FILENAME
        return (primary,) if primary == fallback else (primary, fallback)

    def _find_model(self) -> Path | None:
        for path in self._candidate_model_paths():
            if path.is_file() and path.stat().st_size > 100_000:
                return path
        return None

    def _download_model(self) -> Path | None:
        target = self.storage.root / "models" / MODEL_FILENAME
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".onnx.tmp")
        try:
            with httpx.Client(timeout=httpx.Timeout(60, connect=10), follow_redirects=True, trust_env=False) as client:
                with client.stream("GET", MODEL_URL) as response:
                    response.raise_for_status()
                    with temp.open("wb") as handle:
                        for chunk in response.iter_bytes():
                            handle.write(chunk)
            temp.replace(target)
            return target
        except (httpx.HTTPError, OSError):
            temp.unlink(missing_ok=True)
            return None

    def status(self) -> EnhanceStatusResponse:
        ready = _onnx_available() and self._find_model() is not None
        return EnhanceStatusResponse(
            ai_ready=ready,
            engine="realesrgan_onnx" if ready else "pillow_hq",
            model_name=MODEL_FILENAME,
        )

    def _get_session(self, allow_download: bool = True):
        if not _onnx_available():
            return None
        model_path = self._find_model()
        if model_path is None and allow_download:
            model_path = self._download_model()
        if model_path is None:
            return None
        with _SESSION_LOCK:
            cached = _CACHED_SESSIONS.get(model_path)
            if cached is not None:
                return cached
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            session = ort.InferenceSession(str(model_path), sess_options=options, providers=["CPUExecutionProvider"])
            _CACHED_SESSIONS[model_path] = session
            return session

    @staticmethod
    def _run_onnx_tiled(session, rgb_image: Image.Image) -> Image.Image:
        """Executa Real-ESRGAN x4 em blocos sobrepostos (tiles) para limitar memória e evitar emendas."""
        arr = np.asarray(rgb_image, dtype=np.float32) / 255.0
        h, w, _ = arr.shape
        scale = 4
        out = np.zeros((h * scale, w * scale, 3), dtype=np.float32)
        input_name = session.get_inputs()[0].name

        tiles_x = math.ceil(w / TILE_SIZE)
        tiles_y = math.ceil(h / TILE_SIZE)
        for ty in range(tiles_y):
            for tx in range(tiles_x):
                x0 = tx * TILE_SIZE
                y0 = ty * TILE_SIZE
                x1 = min(x0 + TILE_SIZE, w)
                y1 = min(y0 + TILE_SIZE, h)

                px0 = max(x0 - TILE_PAD, 0)
                py0 = max(y0 - TILE_PAD, 0)
                px1 = min(x1 + TILE_PAD, w)
                py1 = min(y1 + TILE_PAD, h)

                patch = arr[py0:py1, px0:px1, :]
                tensor = np.transpose(patch, (2, 0, 1))[np.newaxis, ...].astype(np.float32)
                pred = session.run(None, {input_name: tensor})[0][0]
                pred = np.clip(np.transpose(pred, (1, 2, 0)), 0.0, 1.0)

                ox0 = (x0 - px0) * scale
                oy0 = (y0 - py0) * scale
                ox1 = (x1 - px0) * scale
                oy1 = (y1 - py0) * scale
                out[y0 * scale:y1 * scale, x0 * scale:x1 * scale, :] = pred[oy0:oy1, ox0:ox1, :]

        out_uint8 = np.round(out * 255.0).astype(np.uint8)
        return Image.fromarray(out_uint8, mode="RGB")

    def upscale_image(self, source: Image.Image, scale: int, sharpen: bool = True, allow_download: bool = True) -> tuple[Image.Image, str]:
        """Amplia a imagem por 2× ou 4× preservando canal alfa e detalhes."""
        rgba = ImageOps.exif_transpose(source).convert("RGBA")
        w, h = rgba.size
        target_w = w * scale
        target_h = h * scale
        if max(w, h) > MAX_AI_INPUT_SIDE or max(target_w, target_h) > MAX_AI_OUTPUT_SIDE:
            raise HTTPException(
                status_code=422,
                detail=f"A imagem ({w} × {h} px) já é grande para ampliação {scale}×. Use escala 2× ou prepare diretamente.",
            )

        has_alpha = rgba.getchannel("A").getextrema()[0] < 255
        alpha_channel = rgba.getchannel("A") if has_alpha else None
        rgb = rgba.convert("RGB")

        session = self._get_session(allow_download=allow_download)
        if session is not None:
            upscaled_x4 = self._run_onnx_tiled(session, rgb)
            result_rgb = upscaled_x4 if scale == 4 else upscaled_x4.resize((target_w, target_h), Image.Resampling.LANCZOS)
            engine = "realesrgan_onnx"
        else:
            result_rgb = rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
            engine = "pillow_hq"

        if sharpen:
            percent = 35 if engine == "realesrgan_onnx" else 75
            result_rgb = result_rgb.filter(ImageFilter.UnsharpMask(radius=1.1, percent=percent, threshold=2))

        if alpha_channel is not None:
            upscaled_alpha = alpha_channel.resize((target_w, target_h), Image.Resampling.LANCZOS)
            out_rgba = result_rgb.convert("RGBA")
            out_rgba.putalpha(upscaled_alpha)
            return out_rgba, engine
        return result_rgb.convert("RGBA"), engine

    def enhance_art(self, art_id: str, payload: ArtEnhanceRequest) -> ArtEnhanceResult:
        art = next((item for item in self.storage.list_arts() if item.id == art_id), None)
        if art is None:
            raise HTTPException(status_code=404, detail="Arte não encontrada.")
        original_path = self.storage.original_path(art.filename)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(original_path) as image:
                    image.load()
                    enhanced, engine = self.upscale_image(image, payload.scale, sharpen=payload.sharpen)
        except HTTPException:
            raise
        except (OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
            raise HTTPException(status_code=422, detail="Não foi possível processar esta imagem.") from exc

        has_alpha = enhanced.getchannel("A").getextrema()[0] < 255
        out_image = enhanced if has_alpha else enhanced.convert("RGB")
        buf = io.BytesIO()
        out_image.save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()
        new_w, new_h = out_image.size

        if payload.replace_original:
            updated = self.storage.replace_art_image(art.id, png_bytes, "PNG", new_w, new_h)
        else:
            stem = Path(art.original_name).stem
            suffix = "IA" if engine == "realesrgan_onnx" else "HD"
            new_name = f"{stem} ({suffix} {payload.scale}x).png"
            updated = self.storage.create_derived_art(
                original_name=new_name,
                content=png_bytes,
                image_format="PNG",
                width=new_w,
                height=new_h,
                project_ids=list(art.project_ids),
                source=art.source,
                source_url=art.source_url,
            )
        return ArtEnhanceResult(
            art=updated,
            engine=engine,
            scale=payload.scale,
            previous_width=art.width,
            previous_height=art.height,
            new_width=new_w,
            new_height=new_h,
        )

    @staticmethod
    def _subject_analysis(image: Image.Image) -> tuple[float, float, float, float, float, float]:
        """Retorna (cx_norm, cy_norm, top_cy_norm, bbox_x0, bbox_y0, bbox_x1, bbox_y1) aproximados."""
        rgba = ImageOps.exif_transpose(image).convert("RGBA")
        max_side = 160
        w, h = rgba.size
        factor = min(1.0, max_side / max(w, h))
        sw, sh = max(8, round(w * factor)), max(8, round(h * factor))
        small = rgba.resize((sw, sh), Image.Resampling.BILINEAR)
        arr = np.asarray(small, dtype=np.float32)
        rgb = arr[:, :, :3]
        alpha = arr[:, :, 3] / 255.0

        # Detecta cor de fundo dominante nas bordas para ignorar margens vazias/brancas.
        border = np.concatenate([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]], axis=0)
        bg_color = np.median(border, axis=0)
        color_dist = np.linalg.norm(rgb - bg_color, axis=2)
        foreground = (alpha > 0.25) & ((color_dist > 18.0) | (alpha > 0.95) & (color_dist > 10.0))

        if np.any(foreground):
            ys, xs = np.where(foreground)
            bx0 = float(xs.min()) / sw
            bx1 = float(xs.max() + 1) / sw
            by0 = float(ys.min()) / sh
            by1 = float(ys.max() + 1) / sh
        else:
            bx0, by0, bx1, by1 = 0.0, 0.0, 1.0, 1.0

        # Saliência por gradiente de borda (detalhes/olhos/contornos) dentro do assunto.
        gray = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
        gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
        energy = (gx + gy) * alpha
        if np.any(foreground):
            energy = energy * foreground.astype(np.float32)

        y_grid, x_grid = np.mgrid[0:sh, 0:sw]
        # Pequeno viés vertical para evitar cortar cabeças/rostos em personagens.
        upper_bias = 1.0 + 0.35 * (1.0 - y_grid / max(1, sh - 1))
        weights = energy * upper_bias
        total = float(weights.sum())
        if total > 1e-3:
            cx = float((weights * (x_grid + 0.5) / sw).sum() / total)
            cy = float((weights * (y_grid + 0.5) / sh).sum() / total)
        else:
            cx = (bx0 + bx1) / 2.0
            cy = (by0 + by1) / 2.0

        # Foco superior para retratos/personagens: prioriza cabeça/rosto (~21% em retratos verticais).
        is_tall = sh > sw * 1.15
        top_ratio = 0.21 if is_tall else 0.30
        best_ratio = 0.28 if is_tall else 0.42
        top_cy = by0 + (by1 - by0) * top_ratio
        # Combina centroide saliente com o centro da caixa para não puxar demais para um canto.
        best_cx = 0.65 * cx + 0.35 * ((bx0 + bx1) / 2.0)
        best_cy = min(0.65 * cy + 0.35 * (by0 + (by1 - by0) * best_ratio), by0 + (by1 - by0) * (0.34 if is_tall else 0.55))
        return best_cx, best_cy, top_cy, bx1 - bx0, by1 - by0

    @staticmethod
    def _transform_for_focus(
        source_w: int,
        source_h: int,
        target_w: int,
        target_h: int,
        focus_x: float,
        focus_y: float,
        scale: float,
    ) -> FrameTransform:
        clamped_scale = max(0.35, min(4.0, round(scale, 3)))
        min_scale = max(target_w / source_w, target_h / source_h)
        effective = min_scale * clamped_scale * 1.002
        resized_w = source_w * effective
        resized_h = source_h * effective
        delta_x = abs(resized_w - target_w) / 2.0
        delta_y = abs(resized_h - target_h) / 2.0

        # Quando resized ~= target (delta mínimo), evita estourar offset para ±1.0 por divisão por ~0.
        if resized_w >= target_w and delta_x > max(2.0, target_w * 0.01):
            off_x = ((focus_x - 0.5) * resized_w) / delta_x
        else:
            off_x = 0.0
        if resized_h >= target_h and delta_y > max(2.0, target_h * 0.01):
            off_y = ((focus_y - 0.5) * resized_h) / delta_y
        else:
            off_y = 0.0

        return FrameTransform(
            offset_x_norm=max(-1.0, min(1.0, round(off_x, 3))),
            offset_y_norm=max(-1.0, min(1.0, round(off_y, 3))),
            scale=clamped_scale,
            rotation_deg=0.0,
        )

    def smart_crops(self, art_id: str, format_record: FormatRecord) -> SmartCropResponse:
        art = next((item for item in self.storage.list_arts() if item.id == art_id), None)
        if art is None:
            raise HTTPException(status_code=404, detail="Arte não encontrada.")
        safe_area, final_area, cut_area = calculate_format_geometry(format_record)
        path = self.storage.original_path(art.filename)
        try:
            with Image.open(path) as source:
                source = ImageOps.exif_transpose(source)
                sw, sh = source.size
                best_cx, best_cy, top_cy, subj_w_norm, subj_h_norm = self._subject_analysis(source)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Não foi possível analisar a imagem.") from exc

        min_scale = max(cut_area.width_px / sw, cut_area.height_px / sh)

        # 1. Melhor recorte: ajusta zoom para destacar o assunto sem exagerar na perda de DPI.
        subj_w_px = max(1.0, subj_w_norm * sw)
        subj_h_px = max(1.0, subj_h_norm * sh)
        desired_scale = min(
            1.45,
            max(1.0, min((final_area.width_px * 0.96) / (subj_w_px * min_scale), (final_area.height_px * 0.96) / (subj_h_px * min_scale))),
        )
        best_frame = self._transform_for_focus(sw, sh, cut_area.width_px, cut_area.height_px, best_cx, best_cy, desired_scale)

        # 2. Foco no topo/rosto: ideal para personagens/retratos em botton circular.
        portrait_frame = self._transform_for_focus(sw, sh, cut_area.width_px, cut_area.height_px, best_cx, top_cy, max(1.0, desired_scale * 1.05))

        # 3. Encaixar inteiro: cabe dentro da área segura com extensão automática na sangria.
        fit_scale = min(safe_area.width_px / sw, safe_area.height_px / sh) / min_scale
        fit_scale = max(0.35, min(1.0, fit_scale))
        fit_frame = FrameTransform(offset_x_norm=0.0, offset_y_norm=0.0, scale=round(fit_scale, 3), rotation_deg=0.0)

        effective_dpi = format_record.dpi / max(min_scale, 1e-9)
        recommend_upscale = effective_dpi < format_record.dpi * 0.85
        recommended_scale: int | None = None
        if recommend_upscale:
            needed = format_record.dpi / max(effective_dpi, 1.0)
            recommended_scale = 4 if needed > 2.2 else 2

        return SmartCropResponse(
            art_id=art.id,
            format_id=format_record.id,
            presets=[
                SmartCropPreset(
                    id="best",
                    label="Melhor recorte",
                    description="Centraliza na área de maior destaque visual sem desperdiçar resolução.",
                    frame=best_frame,
                    bleed_fill="edge_extend",
                ),
                SmartCropPreset(
                    id="portrait",
                    label="Focar topo / rosto",
                    description="Prioriza a parte superior do assunto para evitar cortar cabeças no círculo.",
                    frame=portrait_frame,
                    bleed_fill="edge_extend",
                ),
                SmartCropPreset(
                    id="fit_inside",
                    label="Encaixar inteiro",
                    description="Mantém a arte inteira dentro da área segura e estende as bordas na sangria.",
                    frame=fit_frame,
                    bleed_fill="edge_extend",
                ),
            ],
            recommend_upscale=recommend_upscale,
            recommended_scale=recommended_scale,
        )

    def recommended_auto_frame(self, art: ArtRecord, format_record: FormatRecord) -> tuple[FrameTransform, str, bool]:
        """Escolhe automaticamente o melhor recorte inicial quando não há enquadramento salvo."""
        smart = self.smart_crops(art.id, format_record)
        presets = {preset.id: preset for preset in smart.presets}
        is_tall = art.height > art.width * 1.15
        chosen = presets["portrait"] if is_tall else presets["best"]
        frame = chosen.frame
        # Mantém escala <= 1.15 no automático para preservar área visível no botton sem zoom excessivo.
        if frame.scale > 1.15:
            frame = frame.model_copy(update={"scale": 1.05})
        return frame, chosen.bleed_fill, smart.recommend_upscale


def get_enhancement_service(storage: DiskStorage = Depends(get_storage)) -> EnhancementService:
    return EnhancementService(storage)
