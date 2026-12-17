import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image

from app.services.exports import ExportService


def setup_project_assets(client: TestClient) -> tuple[dict, dict, dict, dict, dict]:
    project = client.post("/api/projects", json={"name": "Projeto de exportação"}).json()
    buffer = BytesIO()
    Image.new("RGB", (160, 120), (45, 115, 88)).save(buffer, format="PNG")
    uploaded = client.post("/api/arts/upload", files=[("files", ("arte ação.png", buffer.getvalue(), "image/png"))])
    art = uploaded.json()[0]
    assert client.post(f"/api/projects/{project['id']}/arts", data={"art_ids": art["id"]}).status_code == 200
    prepared = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "project_id": project["id"], "format_id": "button_44mm"}).json()[0]
    mockup = client.post("/api/mockups/generate", json={"art_ids": [art["id"]], "project_id": project["id"], "format_id": "button_44mm", "style": "studio_single"}).json()[0]
    sheet = client.post("/api/sheets/generate", json={
        "items": [{"prepared_id": prepared["id"]}], "project_id": project["id"],
        "paper_size": "A5",
    }).json()
    return project, art, prepared, mockup, sheet


def test_export_zip_contains_only_selected_assets_and_manifest(client: TestClient, tmp_path: Path) -> None:
    project, _art, prepared, mockup, sheet = setup_project_assets(client)
    response = client.post("/api/exports", json={
        "project_id": project["id"], "include_sheets": True, "include_prepared": True, "include_mockups": True,
        "sheet_ids": [sheet["id"]], "prepared_ids": [prepared["id"]], "mockup_ids": [mockup["id"]],
    })
    assert response.status_code == 201, response.text
    record = response.json()
    archive_response = client.get(record["download_url"])
    assert archive_response.status_code == 200
    assert archive_response.headers["content-type"] == "application/zip"
    assert "attachment" in archive_response.headers["content-disposition"]
    archive_path = tmp_path / "exports" / "packages" / record["filename"]
    assert archive_path.is_file()
    with ZipFile(BytesIO(archive_response.content)) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert all(".." not in Path(name).parts and "\\" not in name for name in names)
        assert "manifesto.json" in names
        assert any(name.startswith("cartelas/") for name in names)
        assert any(name.startswith("preparadas/") for name in names)
        assert any(name.startswith("mockups/") for name in names)
        manifest = json.loads(archive.read("manifesto.json").decode("utf-8"))
        assert manifest["projeto"]["id"] == project["id"]
        assert len(manifest["arquivos"]) == 3
        assert manifest["cartelas"][0]["margem_mm"] == 5
    listed = client.get(f"/api/exports?project_id={project['id']}")
    assert [item["id"] for item in listed.json()] == [record["id"]]
    assert (tmp_path / "exports" / "exports.json").is_file()


def test_export_is_selective_and_rejects_unknown_ids(client: TestClient) -> None:
    project, _art, prepared, _mockup, _sheet = setup_project_assets(client)
    response = client.post("/api/exports", json={
        "project_id": project["id"], "include_sheets": False, "include_prepared": True, "include_mockups": False,
        "prepared_ids": [prepared["id"]],
    })
    assert response.status_code == 201
    item = response.json()
    assert item["included_sheets"] == 0
    assert item["included_prepared"] == 1
    assert item["included_mockups"] == 0
    with ZipFile(BytesIO(client.get(item["download_url"]).content)) as archive:
        assert all(name.startswith("preparadas/") or name == "manifesto.json" for name in archive.namelist())
    missing = client.post("/api/exports", json={
        "project_id": project["id"], "include_sheets": False, "include_prepared": True, "include_mockups": False,
        "prepared_ids": ["inexistente"],
    })
    assert missing.status_code == 404


def test_export_name_sanitization_and_download_not_found(client: TestClient) -> None:
    assert ExportService.safe_name("../../a\u00e7\u00e3o: arte?.png") == "a\u00e7\u00e3o__arte"
    assert client.get("/api/exports/inexistente/download").status_code == 404
    invalid = client.post("/api/exports", json={"include_sheets": False, "include_prepared": False, "include_mockups": False})
    assert invalid.status_code == 422
