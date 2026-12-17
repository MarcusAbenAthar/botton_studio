import io

from fastapi.testclient import TestClient
from PIL import Image

from app.services.media_search import MediaSearchService


def pexels_photo(index: int) -> dict:
    return {
        "id": index, "alt": f"Imagem {index}", "width": 1200, "height": 800,
        "src": {"medium": f"https://images.pexels.test/{index}-preview.jpg", "large2x": f"https://images.pexels.test/{index}.jpg"},
    }


def test_search_paginates_pexels_to_one_hundred(monkeypatch, client: TestClient) -> None:
    monkeypatch.setenv("PEXELS_API_KEY", "chave-teste")
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    monkeypatch.delenv("UNSPLASH_ACCESS_KEY", raising=False)
    calls = []

    async def fake_json(self, url, headers, params):
        calls.append(params.copy())
        page = int(params["page"])
        first = (page - 1) * 80 + 1
        count = int(params["per_page"])
        return {"photos": [pexels_photo(index) for index in range(first, first + count)], "next_page": "next" if page == 1 else None}

    monkeypatch.setattr(MediaSearchService, "_json", fake_json)
    response = client.post("/api/media/search", json={"query": "Solo Leveling", "limit": 100, "orientation": "landscape"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["results"]) == 100
    assert body["results"][0]["source"] == "Pexels"
    assert [call["per_page"] for call in calls] == [80, 80]
    assert [call["page"] for call in calls] == [1, 2]


def test_search_explains_missing_provider_keys(monkeypatch, client: TestClient) -> None:
    for key in ("PEXELS_API_KEY", "PIXABAY_API_KEY", "UNSPLASH_ACCESS_KEY", "PINTEREST_ACCESS_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    response = client.post("/api/media/search", json={"query": "paisagem", "source_mode": "api"})
    assert response.status_code == 503
    assert "PEXELS_API_KEY" in response.json()["detail"]
    assert "download por URL" in response.json()["detail"]


def test_open_search_works_without_api_keys(monkeypatch, client: TestClient) -> None:
    for key in ("PEXELS_API_KEY", "PIXABAY_API_KEY", "UNSPLASH_ACCESS_KEY", "PINTEREST_ACCESS_TOKEN", "WALLHAVEN_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    async def fake_json(self, url, headers, params):
        if "wallhaven.cc" in url:
            return {
                "data": [{
                    "id": "wh1",
                    "dimension_x": 1920,
                    "dimension_y": 1080,
                    "path": "https://w.wallhaven.test/full/wh1.jpg",
                    "thumbs": {"large": "https://th.wallhaven.test/lg/wh1.jpg"},
                }],
                "meta": {"last_page": 1},
            }
        if "openverse.org" in url:
            return {
                "results": [{
                    "id": "ov1",
                    "title": "Ilustração Aberta",
                    "url": "https://cdn.openverse.test/ov1.png",
                    "thumbnail": "https://cdn.openverse.test/ov1-thumb.png",
                    "width": 1000,
                    "height": 1000,
                }],
                "page_count": 1,
            }
        return {
            "query": {
                "pages": {
                    "10": {
                        "pageid": 10,
                        "title": "File:Exemplo.png",
                        "imageinfo": [{
                            "url": "https://upload.wikimedia.test/Exemplo.png",
                            "thumburl": "https://upload.wikimedia.test/thumb/Exemplo.png",
                            "width": 800,
                            "height": 600,
                            "mime": "image/png",
                        }],
                    }
                }
            }
        }

    monkeypatch.setattr(MediaSearchService, "_json", fake_json)
    response = client.post("/api/media/search", json={"query": "Solo Leveling", "limit": 10, "source_mode": "open"})
    assert response.status_code == 200, response.text
    sources = {item["source"] for item in response.json()["results"]}
    assert sources == {"Wallhaven", "Openverse", "Wikimedia"}


def test_pinterest_api_provider_search(monkeypatch, client: TestClient) -> None:
    monkeypatch.setenv("PINTEREST_ACCESS_TOKEN", "pin-token")

    async def fake_json(self, url, headers, params):
        assert "api.pinterest.com/v5/search/pins" in url
        assert headers["Authorization"] == "Bearer pin-token"
        return {
            "items": [{
                "id": "pin123",
                "title": "Botton Anime",
                "media": {
                    "images": {
                        "400x300": {"url": "https://i.pinimg.com/400x300/a.jpg", "width": 400, "height": 300},
                        "originals": {"url": "https://i.pinimg.com/originals/a.jpg", "width": 1200, "height": 1200},
                    }
                },
            }]
        }

    monkeypatch.setattr(MediaSearchService, "_json", fake_json)
    response = client.post("/api/media/search", json={"query": "anime", "providers": ["pinterest"]})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert len(results) == 1
    assert results[0]["source"] == "Pinterest"
    assert results[0]["width"] == 1200


def test_download_extracts_image_from_pinterest_page_html(client: TestClient, monkeypatch) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (80, 80), (140, 60, 180)).save(buffer, format="PNG")
    valid_png = buffer.getvalue()

    async def fake_stream(self, url, max_bytes=25 * 1024 * 1024):
        if "pinterest.com/pin/" in url:
            html_doc = b'<html><head><meta property="og:image" content="https://i.pinimg.com/736x/ab/cd/ef.png"></head></html>'
            return html_doc, "text/html", url
        if "/originals/" in url:
            raise ValueError("originals indisponivel")
        return valid_png, "image/png", url

    async def no_oembed(self, pin_url):
        return None

    monkeypatch.setattr(MediaSearchService, "_stream_public_url", fake_stream)
    monkeypatch.setattr(MediaSearchService, "_resolve_pinterest_oembed_image", no_oembed)
    response = client.post("/api/media/download", json={"items": [{"url": "https://www.pinterest.com/pin/123456789/"}]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["succeeded"] == 1
    assert body["results"][0]["art"]["width"] == 80


def test_download_validates_pillow_and_keeps_partial_success(client: TestClient, monkeypatch, tmp_path) -> None:
    project = client.post("/api/projects", json={"name": "Projeto de imagens"}).json()
    buffer = io.BytesIO()
    Image.new("RGB", (96, 64), (55, 125, 95)).save(buffer, format="PNG")
    valid_png = buffer.getvalue()

    async def fake_fetch(self, url):
        return (valid_png, "image/png") if url.endswith("boa.png") else (b"html invalido", "text/html")

    monkeypatch.setattr(MediaSearchService, "_fetch_bytes", fake_fetch)
    response = client.post("/api/media/download", json={
        "project_id": project["id"],
        "items": [
            {"url": "https://cdn.example.test/boa.png", "title": "Arte de teste"},
            {"url": "https://cdn.example.test/falha.jpg", "title": "Arquivo inválido"},
        ],
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["succeeded"], result["failed"]) == (1, 1)
    art = result["results"][0]["art"]
    assert art["width"] == 96 and art["height"] == 64
    assert art["project_ids"] == [project["id"]]
    assert art["source_url"] == "https://cdn.example.test/boa.png"
    assert (tmp_path / "library" / "arts.json").is_file()
    assert (tmp_path / "library" / "originals" / art["filename"]).is_file()


def test_download_blocks_local_and_non_http_urls(client: TestClient) -> None:
    for url in ("http://127.0.0.1/image.png", "http://localhost/image.png", "file:///etc/passwd", "", "x" * 2050):
        response = client.post("/api/media/download", json={"items": [{"url": url}]})
        assert response.status_code == 200
        assert response.json()["failed"] == 1
