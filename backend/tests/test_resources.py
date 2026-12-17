from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.services.storage import DiskStorage, get_storage


@pytest.fixture
def client(tmp_path: Path):
    app.dependency_overrides[get_storage] = lambda: DiskStorage(tmp_path)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def png_bytes(color: tuple[int, int, int] = (30, 120, 90)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (1200, 800), color).save(buffer, format="PNG")
    return buffer.getvalue()


def test_create_and_list_projects(client: TestClient) -> None:
    created = client.post(
        "/api/projects",
        json={"name": "Coleção de verão", "description": "Artes da coleção", "default_format": "square_50mm"},
    )
    assert created.status_code == 201
    project = created.json()
    assert project["name"] == "Coleção de verão"
    assert project["default_format"] == "square_50mm"
    assert (client.get("/api/projects").json()) == [project]
    assert (client.get(f"/api/projects/{project['id']}").json())["arts"] == []


def test_batch_upload_creates_originals_thumbnails_and_metadata(client: TestClient, tmp_path: Path) -> None:
    response = client.post(
        "/api/arts/upload",
        files=[("files", ("primeira.png", png_bytes(), "image/png")), ("files", ("segunda.png", png_bytes((90, 60, 150)), "image/png"))],
    )
    assert response.status_code == 201
    arts = response.json()
    assert len(arts) == 2
    assert arts[0]["width"] == 1200
    assert arts[0]["height"] == 800
    assert arts[0]["format"] == "PNG"
    assert arts[0]["size_bytes"] > 0
    assert (tmp_path / "library" / "originals" / arts[0]["filename"]).is_file()
    assert (tmp_path / "library" / "thumbnails" / arts[0]["thumbnail_filename"]).is_file()
    thumbnail_response = client.get(f"/api/media/thumbnails/{arts[0]['thumbnail_filename']}")
    original_response = client.get(f"/api/media/originals/{arts[0]['filename']}")
    assert thumbnail_response.status_code == 200
    assert thumbnail_response.headers["content-type"] == "image/webp"
    assert original_response.status_code == 200
    persisted = (tmp_path / "library" / "arts.json").read_text(encoding="utf-8")
    assert "primeira.png" in persisted


def test_rejects_file_with_unsupported_type(client: TestClient) -> None:
    response = client.post(
        "/api/arts/upload",
        files=[("files", ("not-image.txt", b"conteudo", "text/plain"))],
    )
    assert response.status_code == 415
    assert client.get("/api/arts").json() == []


def test_delete_art_removes_files_and_library_entry(client: TestClient, tmp_path: Path) -> None:
    uploaded = client.post("/api/arts/upload", files=[("files", ("arte.png", png_bytes(), "image/png"))])
    art = uploaded.json()[0]
    original = tmp_path / "library" / "originals" / art["filename"]
    thumbnail = tmp_path / "library" / "thumbnails" / art["thumbnail_filename"]
    assert original.exists() and thumbnail.exists()

    deleted = client.delete(f"/api/arts/{art['id']}")
    assert deleted.status_code == 204
    assert not original.exists() and not thumbnail.exists()
    assert client.get("/api/arts").json() == []


def test_link_library_art_and_delete_project(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Projeto"}).json()
    art = client.post("/api/arts/upload", files=[("files", ("arte.png", png_bytes(), "image/png"))]).json()[0]
    linked = client.post(f"/api/projects/{project['id']}/arts", data={"art_ids": art["id"]})
    assert linked.status_code == 200
    assert len(client.get(f"/api/projects/{project['id']}").json()["arts"]) == 1

    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get("/api/projects").json() == []
    assert client.get("/api/arts").json()[0]["project_ids"] == []


@pytest.mark.parametrize(
    ("image_format", "filename", "content_type"),
    [("JPEG", "foto.jpg", "image/jpeg"), ("JPEG", "foto.jpeg", "image/jpeg"), ("WEBP", "foto.webp", "image/webp")],
)
def test_accepts_jpeg_and_webp(client: TestClient, image_format: str, filename: str, content_type: str) -> None:
    buffer = BytesIO()
    Image.new("RGB", (24, 18), (20, 80, 130)).save(buffer, format=image_format)
    response = client.post("/api/arts/upload", files=[("files", (filename, buffer.getvalue(), content_type))])
    assert response.status_code == 201
    assert response.json()[0]["format"] == image_format


def test_rejects_invalid_image_bytes_even_with_valid_mime(client: TestClient) -> None:
    response = client.post("/api/arts/upload", files=[("files", ("quebrada.png", b"not an image", "image/png"))])
    assert response.status_code == 422
    assert client.get("/api/arts").json() == []


def test_uploads_directly_to_project(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Projeto com upload"}).json()
    uploaded = client.post(
        f"/api/projects/{project['id']}/arts",
        files=[("files", ("direta.png", png_bytes(), "image/png"))],
    )
    assert uploaded.status_code == 200
    assert len(client.get(f"/api/projects/{project['id']}").json()["arts"]) == 1
