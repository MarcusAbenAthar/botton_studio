from __future__ import annotations

import hashlib
import io
import math
import threading
import time
import uuid
import warnings
from collections.abc import Callable
from dataclasses import dataclass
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
from app.schemas.resources import (
    ArtEnhanceRequest,
    ArtEnhanceResult,
    ArtRecord,
    EnhanceJobResponse,
    EnhanceStatusResponse,
)
from app.services.geometry import calculate_format_geometry
from app.services.storage import DiskStorage, get_storage

# Compatibilidade: nome/URL históricos do modelo anime.
MODEL_FILENAME = "RealESRGAN_x4plus_anime_6B.onnx"
MODEL_URL = "https://huggingface.co/julienkay/Real-ESRGAN-onnx/resolve/main/onnx/RealESRGAN_x4plus_anime_6B.onnx"
MAX_AI_INPUT_SIDE = 1600
MAX_AI_OUTPUT_SIDE = 4096
TILE_SIZE = 192
TILE_PAD = 16


@dataclass(frozen=True)
class ModelSpec:
    """Modelo ONNX baixável, com SHA-256 esperado fixo.

    Os hashes abaixo são os `lfs.sha256` publicados pela API do Hugging Face
    dos repositórios de origem (conferidos em 2026-12-18):
    - julienkay/Real-ESRGAN-onnx (anime e foto, pesos float16, BSD-3-Clause)
    - fernandotonon/QtMeshEditor-blazeface-onnx (BlazeFace, Apache-2.0)
    Download ou arquivo existente cujo hash não bata é descartado e o
    recurso é tratado como indisponível (fallback), nunca executado.
    """

    filename: str
    url: str
    sha256: str
    min_size: int = 100_000
    download_timeout: int = 120


MODELS: dict[str, ModelSpec] = {
    # Ilustração/anime: linhas limpas; em foto pode plastificar a pele.
    "anime": ModelSpec(
        filename=MODEL_FILENAME,
        url=MODEL_URL,
        sha256="d1b82f791f80a05168f8a9a3b3ae36d6093772ee332f751bb98c99ae69c5d7cc",
    ),
    # Geral/foto: RealESRGAN_x4plus, indicado para fotografia (K-pop, família).
    "photo": ModelSpec(
        filename="RealESRGAN_x4plus.onnx",
        url="https://huggingface.co/julienkay/Real-ESRGAN-onnx/resolve/main/onnx/RealESRGAN_x4plus.onnx",
        sha256="249541812cd304f157c230e5019e2710c3ae91204e7f5bb292cd792b4a44cd0d",
    ),
    # Detector de rosto leve (BlazeFace short-range, entrada 128x128).
    "face": ModelSpec(
        filename="blaze_face_short_range.onnx",
        url="https://huggingface.co/fernandotonon/QtMeshEditor-blazeface-onnx/resolve/main/face_detector.onnx",
        sha256="02a04d5d37c3558dc4d5274f7f8f0f0f01ac94e46c5ffb2cee82395d47e23181",
        download_timeout=20,
    ),
}

_SESSION_LOCK = threading.Lock()
_CACHED_SESSIONS: dict[Path, object] = {}
# Cache de verificação de hash por (caminho, tamanho, mtime) para não reler
# dezenas de MB a cada chamada de status/upscale.
_VERIFIED_FILES: dict[tuple[str, int, int], bool] = {}
_VERIFIED_LOCK = threading.Lock()
# Evita tentar baixar de novo a cada chamada quando a rede/modelo falhou.
_DOWNLOAD_FAILED_AT: dict[str, float] = {}
_DOWNLOAD_RETRY_SECONDS = 600

# Jobs assíncronos de upscale (em memória; somem ao reiniciar o backend).
_JOBS: dict[str, EnhanceJobResponse] = {}
_JOBS_LOCK = threading.Lock()
_MAX_KEPT_JOBS = 50

ProgressCallback = Callable[[int, int], None]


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

    def _candidate_model_paths(self, spec: ModelSpec) -> tuple[Path, ...]:
        primary = self.storage.root / "models" / spec.filename
        fallback = settings.storage_dir / "models" / spec.filename
        return (primary,) if primary == fallback else (primary, fallback)

    @staticmethod
    def _sha256_of(path: Path) -> str | None:
        try:
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            return digest.hexdigest()
        except OSError:
            return None

    def _is_intact(self, path: Path, spec: ModelSpec) -> bool:
        """Confere tamanho mínimo e SHA-256; arquivo reprovado é descartado."""
        try:
            stat = path.stat()
        except OSError:
            return False
        if stat.st_size < spec.min_size:
            return False
        key = (str(path), stat.st_size, stat.st_mtime_ns)
        with _VERIFIED_LOCK:
            cached = _VERIFIED_FILES.get(key)
        if cached is not None:
            return cached
        intact = self._sha256_of(path) == spec.sha256
        with _VERIFIED_LOCK:
            _VERIFIED_FILES[key] = intact
        if not intact:
            # Não executar modelo adulterado/corrompido: descarta e cai no fallback.
            path.unlink(missing_ok=True)
            with _SESSION_LOCK:
                _CACHED_SESSIONS.pop(path, None)
        return intact

    def _find_model(self, spec: ModelSpec) -> Path | None:
        for path in self._candidate_model_paths(spec):
            if path.is_file() and self._is_intact(path, spec):
                return path
        return None

    def _download_model(self, spec: ModelSpec) -> Path | None:
        failed_at = _DOWNLOAD_FAILED_AT.get(spec.filename)
        if failed_at is not None and time.monotonic() - failed_at < _DOWNLOAD_RETRY_SECONDS:
            return None
        target = self.storage.root / "models" / spec.filename
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".onnx.tmp")
        try:
            with httpx.Client(timeout=httpx.Timeout(spec.download_timeout, connect=10), follow_redirects=True, trust_env=False) as client:
                with client.stream("GET", spec.url) as response:
                    response.raise_for_status()
                    with temp.open("wb") as handle:
                        for chunk in response.iter_bytes():
                            handle.write(chunk)
            if not self._is_intact(temp, spec):
                temp.unlink(missing_ok=True)
                _DOWNLOAD_FAILED_AT[spec.filename] = time.monotonic()
                return None
            temp.replace(target)
            return target
        except (httpx.HTTPError, OSError):
            temp.unlink(missing_ok=True)
            _DOWNLOAD_FAILED_AT[spec.filename] = time.monotonic()
            return None

    def status(self) -> EnhanceStatusResponse:
        models = {name: _onnx_available() and self._find_model(spec) is not None
                  for name, spec in MODELS.items() if name != "face"}
        # Pronto se o runtime existe: o modelo é baixado sob demanda no primeiro uso.
        ready = _onnx_available()
        return EnhanceStatusResponse(
            ai_ready=ready,
            engine="realesrgan_onnx" if ready else "pillow_hq",
            model_name=MODEL_FILENAME,
            models=models,
            face_detector_ready=_onnx_available() and self._find_model(MODELS["face"]) is not None,
        )

    def _get_session(self, spec: ModelSpec, allow_download: bool = True):
        if not _onnx_available():
            return None
        model_path = self._find_model(spec)
        if model_path is None and allow_download:
            model_path = self._download_model(spec)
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
    def classify_art_type(image: Image.Image) -> str:
        """Heurística simples ilustração x foto para o modelo "auto".

        Ilustração/anime tende a ter poucas cores distintas e áreas chapadas;
        foto tem gradientes contínuos e muitas cores. Retorna "anime" ou
        "photo". É só um palpite: a tela permite forçar o modelo.
        """
        small = ImageOps.exif_transpose(image).convert("RGB")
        small.thumbnail((128, 128), Image.Resampling.BILINEAR)
        arr = np.asarray(small, dtype=np.float32)
        pixels = arr.reshape(-1, 3)
        # Quantiza para 32 níveis/canal e conta cores distintas.
        quantized = (pixels // 8).astype(np.int32)
        unique_colors = len(np.unique(quantized[:, 0] * 1024 + quantized[:, 1] * 32 + quantized[:, 2]))
        color_ratio = unique_colors / max(1, len(pixels))
        # Fração de vizinhos quase idênticos (área chapada típica de ilustração).
        dx = np.abs(np.diff(arr, axis=1)).max(axis=2)
        dy = np.abs(np.diff(arr, axis=0)).max(axis=2)
        flat_ratio = float(((dx < 4).mean() + (dy < 4).mean()) / 2)
        return "anime" if color_ratio < 0.35 and flat_ratio > 0.45 else "photo"

    def _resolve_model(self, choice: str, image: Image.Image) -> str:
        if choice in ("anime", "photo"):
            return choice
        return self.classify_art_type(image)

    @staticmethod
    def _run_onnx_tiled(session, rgb_image: Image.Image, progress: ProgressCallback | None = None) -> Image.Image:
        """Executa Real-ESRGAN x4 em blocos sobrepostos (tiles) para limitar memória e evitar emendas."""
        arr = np.asarray(rgb_image, dtype=np.float32) / 255.0
        h, w, _ = arr.shape
        scale = 4
        out = np.zeros((h * scale, w * scale, 3), dtype=np.float32)
        input_name = session.get_inputs()[0].name

        tiles_x = math.ceil(w / TILE_SIZE)
        tiles_y = math.ceil(h / TILE_SIZE)
        tiles_total = tiles_x * tiles_y
        tiles_done = 0
        if progress is not None:
            progress(0, tiles_total)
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
                tiles_done += 1
                if progress is not None:
                    progress(tiles_done, tiles_total)

        out_uint8 = np.round(out * 255.0).astype(np.uint8)
        return Image.fromarray(out_uint8, mode="RGB")

    def upscale_image(
        self,
        source: Image.Image,
        scale: int,
        sharpen: bool = True,
        allow_download: bool = True,
        model: str = "auto",
        progress: ProgressCallback | None = None,
    ) -> tuple[Image.Image, str, str | None]:
        """Amplia por 2× ou 4×. Retorna (imagem, engine, modelo usado ou None).

        `model`: "anime" (ilustração), "photo" (foto) ou "auto" (heurística).
        Se o modelo escolhido estiver indisponível, tenta o outro antes do
        fallback Pillow. `progress(tiles_done, tiles_total)` é chamado a cada
        tile (1/1 no fallback) para alimentar o job assíncrono.
        """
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

        chosen = self._resolve_model(model, rgb)
        session = self._get_session(MODELS[chosen], allow_download=allow_download)
        if session is None:
            other = "photo" if chosen == "anime" else "anime"
            session = self._get_session(MODELS[other], allow_download=allow_download)
            if session is not None:
                chosen = other
        model_used: str | None = None
        if session is not None:
            upscaled_x4 = self._run_onnx_tiled(session, rgb, progress=progress)
            result_rgb = upscaled_x4 if scale == 4 else upscaled_x4.resize((target_w, target_h), Image.Resampling.LANCZOS)
            engine = "realesrgan_onnx"
            model_used = chosen
        else:
            result_rgb = rgb.resize((target_w, target_h), Image.Resampling.LANCZOS)
            engine = "pillow_hq"
            if progress is not None:
                progress(1, 1)

        if sharpen:
            percent = 35 if engine == "realesrgan_onnx" else 75
            result_rgb = result_rgb.filter(ImageFilter.UnsharpMask(radius=1.1, percent=percent, threshold=2))

        if alpha_channel is not None:
            upscaled_alpha = alpha_channel.resize((target_w, target_h), Image.Resampling.LANCZOS)
            out_rgba = result_rgb.convert("RGBA")
            out_rgba.putalpha(upscaled_alpha)
            return out_rgba, engine, model_used
        return result_rgb.convert("RGBA"), engine, model_used

    def enhance_art(
        self,
        art_id: str,
        payload: ArtEnhanceRequest,
        progress: ProgressCallback | None = None,
    ) -> ArtEnhanceResult:
        art = next((item for item in self.storage.list_arts() if item.id == art_id), None)
        if art is None:
            raise HTTPException(status_code=404, detail="Arte não encontrada.")
        original_path = self.storage.original_path(art.filename)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(original_path) as image:
                    image.load()
                    enhanced, engine, model_used = self.upscale_image(
                        image, payload.scale, sharpen=payload.sharpen,
                        model=payload.model, progress=progress,
                    )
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
            model_used=model_used,  # type: ignore[arg-type]
            scale=payload.scale,
            previous_width=art.width,
            previous_height=art.height,
            new_width=new_w,
            new_height=new_h,
        )

    # -- Jobs assíncronos de upscale -------------------------------------
    # O endpoint síncrono continua existindo; o job evita travar a requisição
    # (CPU pode levar minutos) e expõe progresso por tiles para a tela.

    def start_enhance_job(self, art_id: str, payload: ArtEnhanceRequest) -> EnhanceJobResponse:
        if not any(item.id == art_id for item in self.storage.list_arts()):
            raise HTTPException(status_code=404, detail="Arte não encontrada.")
        job = EnhanceJobResponse(id=uuid.uuid4().hex, art_id=art_id, status="queued")
        with _JOBS_LOCK:
            _JOBS[job.id] = job
            while len(_JOBS) > _MAX_KEPT_JOBS:
                _JOBS.pop(next(iter(_JOBS)))
        thread = threading.Thread(target=self._run_enhance_job, args=(job.id, art_id, payload), daemon=True)
        thread.start()
        return job

    def get_enhance_job(self, job_id: str) -> EnhanceJobResponse:
        with _JOBS_LOCK:
            job = _JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job de melhoria não encontrado (pode ter expirado ao reiniciar o backend).")
        return job

    def _update_job(self, job_id: str, **changes: object) -> None:
        with _JOBS_LOCK:
            current = _JOBS.get(job_id)
            if current is not None:
                _JOBS[job_id] = current.model_copy(update=changes)

    def _run_enhance_job(self, job_id: str, art_id: str, payload: ArtEnhanceRequest) -> None:
        self._update_job(job_id, status="running")

        def on_progress(done: int, total: int) -> None:
            percent = round(done * 100 / total) if total else 0
            self._update_job(job_id, progress=min(99, percent), tiles_done=done, tiles_total=total)

        try:
            result = self.enhance_art(art_id, payload, progress=on_progress)
        except HTTPException as exc:
            self._update_job(job_id, status="error", error=str(exc.detail))
        except Exception:  # noqa: BLE001 - job não pode derrubar a thread em silêncio
            self._update_job(job_id, status="error", error="Não foi possível melhorar a imagem.")
        else:
            self._update_job(job_id, status="done", progress=100, result=result)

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

    # -- Detecção de rosto (opcional) ------------------------------------
    # BlazeFace short-range: entrada 128x128 RGB em [-1, 1], saídas
    # regressores [1, 896, 16] e classificadores [1, 896, 1]. Se o modelo ou
    # o runtime estiverem indisponíveis (ou o download falhar na integridade),
    # retorna None e o preset usa a heurística de saliência existente.

    @staticmethod
    def _blazeface_anchors() -> np.ndarray:
        anchors: list[tuple[float, float]] = []
        for stride, per_cell in ((8, 2), (16, 6)):
            cells = 128 // stride
            for row in range(cells):
                for col in range(cells):
                    center = ((col + 0.5) / cells, (row + 0.5) / cells)
                    anchors.extend([center] * per_cell)
        return np.asarray(anchors, dtype=np.float32)  # (896, 2) em x, y normalizados

    def detect_face(self, image: Image.Image) -> tuple[float, float, float, float] | None:
        """Retorna (cx, cy, largura, altura) normalizados do rosto principal."""
        session = self._get_session(MODELS["face"], allow_download=True)
        if session is None:
            return None
        try:
            rgb = ImageOps.exif_transpose(image).convert("RGB").resize((128, 128), Image.Resampling.BILINEAR)
            arr = np.asarray(rgb, dtype=np.float32) / 127.5 - 1.0
            input_meta = session.get_inputs()[0]
            shape = input_meta.shape
            if len(shape) == 4 and shape[1] == 3:  # NCHW
                tensor = np.transpose(arr, (2, 0, 1))[np.newaxis, ...]
            else:  # NHWC, contrato do BlazeFace/MediaPipe
                tensor = arr[np.newaxis, ...]
            outputs = [np.asarray(out, dtype=np.float32) for out in session.run(None, {input_meta.name: tensor})]
            regressors = next(out.reshape(-1, 16) for out in outputs if out.size == 896 * 16)
            logits = next(out.reshape(-1) for out in outputs if out.size == 896)
        except Exception:  # noqa: BLE001 - detector é opcional; qualquer falha cai na heurística
            return None
        scores = 1.0 / (1.0 + np.exp(-np.clip(logits, -100.0, 100.0)))
        anchors = self._blazeface_anchors()
        if len(scores) != len(anchors):
            return None
        boxes = np.empty((len(anchors), 4), dtype=np.float32)  # cx, cy, w, h
        boxes[:, 0] = anchors[:, 0] + regressors[:, 0] / 128.0
        boxes[:, 1] = anchors[:, 1] + regressors[:, 1] / 128.0
        boxes[:, 2] = np.abs(regressors[:, 2]) / 128.0
        boxes[:, 3] = np.abs(regressors[:, 3]) / 128.0
        # NMS simples por IoU; fica o rosto de maior score (principal).
        order = np.argsort(-scores)
        kept: list[int] = []
        for idx in order:
            if scores[idx] < 0.5:
                break
            cx, cy, w, h = boxes[idx]
            if w <= 0 or h <= 0:
                continue
            duplicate = False
            for other in kept:
                ox, oy, ow, oh = boxes[other]
                inter_w = max(0.0, min(cx + w / 2, ox + ow / 2) - max(cx - w / 2, ox - ow / 2))
                inter_h = max(0.0, min(cy + h / 2, oy + oh / 2) - max(cy - h / 2, oy - oh / 2))
                inter = inter_w * inter_h
                union = w * h + ow * oh - inter
                if union > 0 and inter / union > 0.3:
                    duplicate = True
                    break
            if not duplicate:
                kept.append(int(idx))
        if not kept:
            return None
        cx, cy, w, h = (float(v) for v in boxes[kept[0]])
        return (min(1.0, max(0.0, cx)), min(1.0, max(0.0, cy)), min(1.0, w), min(1.0, h))

    @staticmethod
    def circular_subject_scale(
        subj_w_px: float,
        subj_h_px: float,
        min_scale: float,
        safe_diameter_px: float,
        desired_scale: float,
    ) -> float:
        """Limita o zoom para o assunto caber no círculo seguro inscrito.

        Num formato circular os cantos do quadrado final somem na dobra: quem
        manda é o círculo. O assunto (retângulo) só está garantido dentro do
        círculo se a sua diagonal couber no diâmetro seguro.
        """
        diagonal = math.hypot(max(1.0, subj_w_px), max(1.0, subj_h_px)) * min_scale
        if diagonal <= 0:
            return desired_scale
        max_scale = (safe_diameter_px * 0.98) / diagonal
        return max(0.35, min(desired_scale, max_scale))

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
                face = self.detect_face(source)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Não foi possível analisar a imagem.") from exc

        min_scale = max(cut_area.width_px / sw, cut_area.height_px / sh)

        # 1. Melhor recorte: ajusta zoom para destacar o assunto sem exagerar na perda de DPI.
        subj_w_px = max(1.0, subj_w_norm * sw)
        subj_h_px = max(1.0, subj_h_norm * sh)
        is_circular = format_record.shape == "circular"
        desired_scale = min(
            1.45,
            max(1.0, min((final_area.width_px * 0.96) / (subj_w_px * min_scale), (final_area.height_px * 0.96) / (subj_h_px * min_scale))),
        )
        if is_circular:
            # Garante o assunto dentro do círculo seguro, não só do quadrado final.
            desired_scale = self.circular_subject_scale(
                subj_w_px, subj_h_px, min_scale, safe_area.width_px, desired_scale
            )
        best_frame = self._transform_for_focus(sw, sh, cut_area.width_px, cut_area.height_px, best_cx, best_cy, desired_scale)

        # 2. Foco no rosto: detector BlazeFace quando disponível; senão, heurística de topo.
        if face is not None:
            face_cx, face_cy, face_w, face_h = face
            portrait_scale = max(1.0, desired_scale * 1.05)
            if is_circular:
                portrait_scale = self.circular_subject_scale(
                    max(1.0, face_w * sw * 2.2), max(1.0, face_h * sh * 2.2),
                    min_scale, safe_area.width_px, portrait_scale,
                )
            portrait_frame = self._transform_for_focus(sw, sh, cut_area.width_px, cut_area.height_px, face_cx, face_cy, portrait_scale)
            portrait_description = "Centraliza no rosto detectado, sem cortar a cabeça no círculo."
        else:
            portrait_frame = self._transform_for_focus(sw, sh, cut_area.width_px, cut_area.height_px, best_cx, top_cy, max(1.0, desired_scale * 1.05))
            portrait_description = "Prioriza a parte superior do assunto para evitar cortar cabeças no círculo."

        # 3. Encaixar inteiro: cabe dentro da área segura com extensão automática na sangria.
        # No circular, a arte inteira precisa caber no quadrado inscrito no círculo seguro.
        fit_w = safe_area.width_px / math.sqrt(2) if is_circular else safe_area.width_px
        fit_h = safe_area.height_px / math.sqrt(2) if is_circular else safe_area.height_px
        fit_scale = min(fit_w / sw, fit_h / sh) / min_scale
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
                    description=portrait_description,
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
            original_effective_dpi=effective_dpi,
            face_detected=face is not None,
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
