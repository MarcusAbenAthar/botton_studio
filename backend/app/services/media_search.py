import asyncio
import html
import io
import ipaddress
import os
import re
import socket
import unicodedata
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

import httpx
from fastapi import Depends, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from starlette.datastructures import Headers

from app.schemas.media_search import ImageCandidate, ImageDownloadRequest, ImageDownloadResponse, ImageDownloadResult, ImageSearchRequest, ImageSearchResponse
from app.services.storage import DiskStorage, get_storage

MAX_REMOTE_IMAGE_BYTES = 25 * 1024 * 1024
MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
HTTP_TIMEOUT_SECONDS = 15
OPEN_PROVIDERS = ("wallhaven", "openverse", "wikimedia")
API_PROVIDERS = (
    ("pexels", "PEXELS_API_KEY"),
    ("pixabay", "PIXABAY_API_KEY"),
    ("unsplash", "UNSPLASH_ACCESS_KEY"),
    ("pinterest", "PINTEREST_ACCESS_TOKEN"),
)
PROVIDER_ENV_MAP = {name: key for name, key in API_PROVIDERS}
USER_AGENT = "BottonStudio/0.1 (local artwork preparation)"


class MediaSearchService:
    async def _json(self, url: str, headers: dict[str, str], params: dict[str, str | int]) -> dict:
        timeout = httpx.Timeout(HTTP_TIMEOUT_SECONDS, connect=5)
        merged_headers = {"User-Agent": USER_AGENT, **headers}
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = await client.get(url, headers=merged_headers, params=params)
            response.raise_for_status()
            value = response.json()
            if not isinstance(value, dict):
                raise ValueError("Resposta inesperada do provedor de imagens.")
            return value

    async def _provider_results(self, provider: str, request: ImageSearchRequest) -> list[ImageCandidate]:
        results: list[ImageCandidate] = []
        seen: set[str] = set()
        page = 1
        bookmark: str | None = None
        while len(results) < request.limit:
            if provider == "pexels":
                per_page = 80
                data = await self._json("https://api.pexels.com/v1/search", {"Authorization": os.environ["PEXELS_API_KEY"]}, {"query": request.query, "per_page": per_page, "page": page})
                rows = data.get("photos", [])
                for row in rows:
                    src = row.get("src") or {}
                    self._append_candidate(results, seen, ImageCandidate(
                        id=f"pexels:{row['id']}", title=row.get("alt") or f"Imagem do Pexels {row['id']}",
                        preview_url=src.get("medium") or src.get("small"), image_url=src.get("large2x") or src.get("original"),
                        width=row["width"], height=row["height"], source="Pexels",
                    ), request)
                if not rows or not data.get("next_page"):
                    break
            elif provider == "pixabay":
                per_page = 100
                data = await self._json("https://pixabay.com/api/", {}, {"key": os.environ["PIXABAY_API_KEY"], "q": request.query, "per_page": per_page, "page": page, "image_type": "photo", "safesearch": "true"})
                rows = data.get("hits", [])
                for row in rows:
                    image_url = row.get("largeImageURL") or row.get("webformatURL")
                    self._append_candidate(results, seen, ImageCandidate(
                        id=f"pixabay:{row['id']}", title=row.get("tags") or f"Imagem do Pixabay {row['id']}",
                        preview_url=row.get("previewURL") or row.get("webformatURL"), image_url=image_url,
                        width=row["imageWidth"], height=row["imageHeight"], source="Pixabay",
                    ), request)
                if not rows or page * per_page >= int(data.get("totalHits", 0)):
                    break
            elif provider == "unsplash":
                per_page = 30
                data = await self._json("https://api.unsplash.com/search/photos", {"Authorization": f"Client-ID {os.environ['UNSPLASH_ACCESS_KEY']}"}, {"query": request.query, "per_page": per_page, "page": page, "content_filter": "high"})
                rows = data.get("results", [])
                for row in rows:
                    urls = row.get("urls") or {}
                    self._append_candidate(results, seen, ImageCandidate(
                        id=f"unsplash:{row['id']}", title=row.get("alt_description") or row.get("description") or "Imagem do Unsplash",
                        preview_url=urls.get("small") or urls.get("thumb"), image_url=urls.get("regular") or urls.get("full"),
                        width=row["width"], height=row["height"], source="Unsplash",
                    ), request)
                if not rows or page >= int(data.get("total_pages", 0)):
                    break
            elif provider == "pinterest":
                params: dict[str, str | int] = {"query": request.query, "page_size": 50}
                if bookmark:
                    params["bookmark"] = bookmark
                data = await self._json("https://api.pinterest.com/v5/search/pins", {"Authorization": f"Bearer {os.environ['PINTEREST_ACCESS_TOKEN']}"}, params)
                rows = data.get("items", [])
                for row in rows:
                    images = (row.get("media") or {}).get("images") or {}
                    best = images.get("originals") or images.get("1200x") or images.get("600x") or next(iter(images.values()), {})
                    preview = images.get("400x300") or images.get("600x") or best
                    img_url = best.get("url")
                    prev_url = preview.get("url") or img_url
                    w = int(best.get("width") or 0)
                    h = int(best.get("height") or 0)
                    if img_url and prev_url and w > 0 and h > 0:
                        self._append_candidate(results, seen, ImageCandidate(
                            id=f"pinterest:{row['id']}", title=row.get("title") or row.get("description") or f"Pin {row['id']}",
                            preview_url=prev_url, image_url=img_url, width=w, height=h, source="Pinterest",
                        ), request)
                bookmark = data.get("bookmark")
                if not rows or not bookmark:
                    break
            elif provider == "wallhaven":
                params = {"q": request.query, "purity": "100", "categories": "111", "page": page}
                wallhaven_key = os.getenv("WALLHAVEN_API_KEY", "").strip()
                if wallhaven_key:
                    params["apikey"] = wallhaven_key
                data = await self._json("https://wallhaven.cc/api/v1/search", {}, params)
                rows = data.get("data", [])
                for row in rows:
                    image_url = row.get("path")
                    thumbs = row.get("thumbs") or {}
                    preview_url = thumbs.get("large") or thumbs.get("original") or thumbs.get("small") or image_url
                    width = row.get("dimension_x")
                    height = row.get("dimension_y")
                    if image_url and preview_url and isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
                        self._append_candidate(results, seen, ImageCandidate(
                            id=f"wallhaven:{row['id']}", title=f"Wallhaven {row['id']}",
                            preview_url=preview_url, image_url=image_url, width=width, height=height, source="Wallhaven",
                        ), request)
                meta = data.get("meta") or {}
                if not rows or page >= int(meta.get("last_page", page)):
                    break
            elif provider == "openverse":
                params = {"q": request.query, "page": page, "page_size": 20, "extension": "jpg,png,webp"}
                data = await self._json("https://api.openverse.org/v1/images/", {}, params)
                rows = data.get("results", [])
                for row in rows:
                    image_url = row.get("url")
                    preview_url = row.get("thumbnail") or image_url
                    width = row.get("width")
                    height = row.get("height")
                    if image_url and preview_url and isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
                        self._append_candidate(results, seen, ImageCandidate(
                            id=f"openverse:{row['id']}", title=row.get("title") or f"Openverse {row['id']}",
                            preview_url=preview_url, image_url=image_url, width=width, height=height, source="Openverse",
                        ), request)
                if not rows or page >= int(data.get("page_count", page)):
                    break
            else:
                # wikimedia
                params = {
                    "action": "query",
                    "generator": "search",
                    "gsrnamespace": 6,
                    "gsrsearch": f"filetype:bitmap {request.query}",
                    "gsrlimit": 50,
                    "gsroffset": (page - 1) * 50,
                    "prop": "imageinfo",
                    "iiprop": "url|size|mime",
                    "iiurlwidth": 480,
                    "format": "json",
                }
                data = await self._json("https://commons.wikimedia.org/w/api.php", {}, params)
                pages = (data.get("query") or {}).get("pages") or {}
                for page_obj in pages.values():
                    info = (page_obj.get("imageinfo") or [None])[0]
                    if not info or info.get("mime") not in {"image/jpeg", "image/png", "image/webp"}:
                        continue
                    image_url = info.get("url")
                    preview_url = info.get("thumburl") or image_url
                    width = info.get("width")
                    height = info.get("height")
                    if image_url and preview_url and isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
                        title = (page_obj.get("title") or "").removeprefix("File:") or "Wikimedia Commons"
                        self._append_candidate(results, seen, ImageCandidate(
                            id=f"wikimedia:{page_obj.get('pageid', image_url)}", title=title,
                            preview_url=preview_url, image_url=image_url, width=width, height=height, source="Wikimedia",
                        ), request)
                if not pages or "continue" not in data:
                    break
            page += 1
        return results

    @staticmethod
    def _append_candidate(results: list[ImageCandidate], seen: set[str], candidate: ImageCandidate, request: ImageSearchRequest) -> None:
        orientation_matches = (
            request.orientation is None
            or (request.orientation == "landscape" and candidate.width > candidate.height)
            or (request.orientation == "portrait" and candidate.height > candidate.width)
            or (request.orientation == "square" and candidate.width == candidate.height)
        )
        if len(results) < request.limit and str(candidate.image_url) not in seen and orientation_matches and (request.minimum_width is None or candidate.width >= request.minimum_width):
            seen.add(str(candidate.image_url))
            results.append(candidate)

    async def search(self, request: ImageSearchRequest) -> ImageSearchResponse:
        configured_api = [name for name, key in API_PROVIDERS if os.getenv(key, "").strip()]
        if request.providers:
            providers = []
            for provider in request.providers:
                if provider in OPEN_PROVIDERS or provider in configured_api:
                    if provider not in providers:
                        providers.append(provider)
            if not providers:
                raise HTTPException(
                    status_code=503,
                    detail="Os provedores selecionados exigem chave no .env (PEXELS_API_KEY, PIXABAY_API_KEY, UNSPLASH_ACCESS_KEY ou PINTEREST_ACCESS_TOKEN). Use buscas abertas ou o download por URL.",
                )
        elif request.source_mode == "api":
            providers = configured_api
            if not providers:
                raise HTTPException(
                    status_code=503,
                    detail="Busca por API indisponível: configure PEXELS_API_KEY, PIXABAY_API_KEY, UNSPLASH_ACCESS_KEY ou PINTEREST_ACCESS_TOKEN no .env. O modo aberto e o download por URL continuam disponíveis.",
                )
        elif request.source_mode == "open":
            providers = list(OPEN_PROVIDERS)
        else:
            providers = [*configured_api, *OPEN_PROVIDERS]

        candidates: list[ImageCandidate] = []
        warnings: list[str] = []
        seen: set[str] = set()
        for provider in providers:
            if len(candidates) >= request.limit:
                break
            try:
                provider_request = request.model_copy(update={"limit": request.limit - len(candidates)})
                found = await self._provider_results(provider, provider_request)
                for item in found:
                    if str(item.image_url) not in seen:
                        seen.add(str(item.image_url))
                        candidates.append(item)
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                warnings.append(f"Não foi possível consultar {provider.capitalize()}: {exc.__class__.__name__}.")
        if not candidates and warnings:
            raise HTTPException(status_code=502, detail="Os provedores consultados não retornaram resultados no momento.")
        return ImageSearchResponse(query=request.query, limit=request.limit, results=candidates[:request.limit], warnings=warnings)

    @staticmethod
    async def validate_public_url(url: str) -> None:
        try:
            if not url or len(url) > 2048:
                raise ValueError("URL vazia ou longa demais")
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("URL inválida")
            if parsed.port not in (None, 80 if parsed.scheme == "http" else 443):
                raise ValueError("Porta não permitida")
            hostname = parsed.hostname.rstrip(".").casefold()
            if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith((".localhost", ".local", ".internal")):
                raise ValueError("Endereço local não permitido")
            try:
                addresses = [ipaddress.ip_address(hostname)]
            except ValueError:
                records = await asyncio.wait_for(
                    asyncio.to_thread(socket.getaddrinfo, hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM),
                    timeout=5,
                )
                addresses = [ipaddress.ip_address(record[4][0]) for record in records]
            if not addresses or any(not address.is_global for address in addresses):
                raise ValueError("Endereço local ou privado não permitido")
        except (ValueError, OSError, socket.gaierror) as exc:
            raise HTTPException(status_code=422, detail="A URL precisa ser HTTP/HTTPS e apontar para um endereço público, sem redirecionamentos para rede local.") from exc

    @staticmethod
    def _is_pinterest_url(url: str) -> bool:
        host = (urlsplit(url).hostname or "").casefold()
        return host == "pin.it" or host == "pinterest.com" or host.endswith(".pinterest.com")

    @staticmethod
    def _extract_image_url_from_html(body: bytes, base_url: str) -> str | None:
        text = body[:MAX_HTML_BYTES].decode("utf-8", errors="ignore")
        patterns = (
            r'<meta[^>]+property=["\']og:image(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image(?::secure_url)?["\']',
            r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']',
            r'(https://i\.pinimg\.com/(?:originals|736x|564x)/[a-zA-Z0-9/_.-]+\.(?:jpg|jpeg|png|webp))',
        )
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                return urljoin(base_url, html.unescape(match.group(1)))
        return None

    async def _resolve_pinterest_oembed_image(self, pin_url: str) -> str | None:
        oembed_url = f"https://www.pinterest.com/oembed.json?url={quote(pin_url, safe='')}"
        try:
            data = await self._json(oembed_url, {}, {})
            thumb = data.get("thumbnail_url")
            if isinstance(thumb, str) and thumb.startswith(("http://", "https://")):
                return thumb
        except (httpx.HTTPError, ValueError):
            pass
        return None

    async def _stream_public_url(self, url: str, max_bytes: int = MAX_REMOTE_IMAGE_BYTES) -> tuple[bytes, str | None, str]:
        current_url = url
        timeout = httpx.Timeout(HTTP_TIMEOUT_SECONDS, connect=5)
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                await self.validate_public_url(current_url)
                async with client.stream("GET", current_url, headers={"User-Agent": USER_AGENT}) as response:
                    if 300 <= response.status_code < 400:
                        location = response.headers.get("location")
                        if not location:
                            raise ValueError("Redirecionamento sem destino válido.")
                        current_url = urljoin(current_url, location)
                        continue
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "").split(";")[0].casefold()
                    limit = MAX_HTML_BYTES if content_type == "text/html" else max_bytes
                    content_length = response.headers.get("content-length")
                    if content_length:
                        try:
                            parsed_length = int(content_length)
                        except ValueError as exc:
                            raise ValueError("Cabeçalho Content-Length inválido.") from exc
                        if parsed_length > limit:
                            raise ValueError("A imagem ultrapassa o limite permitido.")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > limit:
                            raise ValueError("A imagem ultrapassa o limite permitido.")
                    return bytes(body), content_type, current_url
        raise ValueError("Número máximo de redirecionamentos excedido.")

    async def _fetch_bytes(self, url: str) -> tuple[bytes, str | None]:
        try:
            body, content_type, resolved_url = await self._stream_public_url(url)
            if content_type == "text/html":
                extracted: str | None = None
                if self._is_pinterest_url(resolved_url):
                    extracted = await self._resolve_pinterest_oembed_image(resolved_url)
                if not extracted:
                    extracted = self._extract_image_url_from_html(body, resolved_url)
                if not extracted:
                    raise ValueError("Nenhuma imagem válida encontrada na página informada.")
                # Tenta versão original no Pinterest se vier miniatura redimensionada, com fallback seguro.
                candidates = [extracted]
                if "i.pinimg.com/" in extracted:
                    upgraded = re.sub(r"/(?:236x|474x|564x|736x)/", "/originals/", extracted)
                    if upgraded != extracted:
                        candidates.insert(0, upgraded)
                for candidate in candidates:
                    try:
                        img_bytes, img_type, _ = await self._stream_public_url(candidate)
                        if img_type != "text/html":
                            return img_bytes, img_type
                    except (httpx.HTTPError, ValueError, HTTPException):
                        continue
                raise ValueError("Não foi possível baixar a imagem extraída da página.")
            return body, content_type
        except (httpx.HTTPError, ValueError) as exc:
            raise ValueError("Não foi possível baixar a imagem (URL inválida, indisponível ou acima do limite).") from exc

    async def download(self, request: ImageDownloadRequest, storage: DiskStorage) -> ImageDownloadResponse:
        if request.project_id:
            storage.get_project(request.project_id)
        semaphore = asyncio.Semaphore(5)

        async def process(item) -> ImageDownloadResult:
            url = str(item.url)
            async with semaphore:
                try:
                    content, _content_type = await self._fetch_bytes(url)
                    actual_format = self._validate_image(content)
                    extension, mime = {"PNG": (".png", "image/png"), "JPEG": (".jpg", "image/jpeg"), "WEBP": (".webp", "image/webp")}[actual_format]
                    raw_name = item.title or Path(urlsplit(url).path).name or "imagem"
                    safe_name = self._safe_filename(raw_name, extension)
                    upload = UploadFile(filename=safe_name, file=io.BytesIO(content), headers=Headers({"content-type": mime}))
                    art = (await storage.upload_arts([upload], project_id=request.project_id))[0]
                    art = storage.set_art_source(art.id, url, item.source)
                    return ImageDownloadResult(url=url, success=True, art=art)
                except HTTPException as exc:
                    return ImageDownloadResult(url=url, success=False, error=str(exc.detail))
                except Exception:
                    return ImageDownloadResult(url=url, success=False, error="Não foi possível baixar ou validar esta imagem.")

        results = await asyncio.gather(*(process(item) for item in request.items))
        succeeded = sum(result.success for result in results)
        return ImageDownloadResponse(succeeded=succeeded, failed=len(results) - succeeded, results=results)

    @staticmethod
    def _validate_image(content: bytes) -> str:
        try:
            with Image.open(io.BytesIO(content)) as image:
                image_format = image.format
                image.verify()
            if image_format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Formato de imagem não permitido.")
            return image_format
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError("O conteúdo baixado não é uma imagem PNG, JPG ou WEBP válida.") from exc

    @staticmethod
    def _safe_filename(value: str, extension: str) -> str:
        name = unicodedata.normalize("NFC", Path(value).name)
        stem = Path(name).stem
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem)
        stem = re.sub(r"\s+", "_", stem).strip(" ._")[:100] or "imagem"
        return f"{stem}{extension}"


def get_media_search_service() -> MediaSearchService:
    return MediaSearchService()
