from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image


def prepared_art(client: TestClient, name: str, format_id: str) -> dict:
    buffer = BytesIO()
    Image.new("RGB", (180, 130), (210, 90, 80)).save(buffer, format="PNG")
    uploaded = client.post("/api/arts/upload", files=[("files", (name, buffer.getvalue(), "image/png"))])
    assert uploaded.status_code == 201
    art = uploaded.json()[0]
    response = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": format_id})
    assert response.status_code == 201
    return response.json()[0]


def test_auto_fill_sheet_persistence(client: TestClient, tmp_path: Path) -> None:
    item = prepared_art(client, "arte.png", "button_44mm")
    response = client.post("/api/sheets/generate", json={
        "items": [{"prepared_id": item["id"]}],
        "paper_size": "A4",
    })
    assert response.status_code == 201, response.text
    sheet = response.json()
    assert sheet["paper_size"] == "A4"
    assert sheet["total_pieces"] > 0
    assert sheet["total_pages"] >= 1
    assert sheet["capacity_per_page"] > 0
    assert all(page["width_mm"] == 210 and page["height_mm"] == 297 for page in sheet["pages"])
    assert sum(page["piece_count"] for page in sheet["pages"]) == sheet["total_pieces"]
    assert all((tmp_path / "sheets" / "images" / page["filename"]).is_file() for page in sheet["pages"])
    assert client.get("/api/sheets?project_id=missing").json() == []
    assert len(client.get("/api/sheets").json()) == 1


def test_auto_fill_populates_a5_with_rectangular_preparation(client: TestClient, tmp_path: Path) -> None:
    item = prepared_art(client, "quadrado.png", "square_50mm")
    response = client.post("/api/sheets/generate", json={
        "items": [{"prepared_id": item["id"]}],
        "paper_size": "A5",
    })
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["total_pages"] == 1
    assert record["total_pieces"] == record["capacity_per_page"]
    assert record["total_pieces"] > 1
    page = record["pages"][0]
    assert (page["width_px"], page["height_px"]) == (round(148 / 25.4 * 300), round(210 / 25.4 * 300))
    image_response = client.get(page["image_url"])
    assert image_response.status_code == 200
    with Image.open(BytesIO(image_response.content)) as image:
        assert image.size == (page["width_px"], page["height_px"])


def test_sheet_rejects_unknown_preparation_and_unsafe_media_path(client: TestClient) -> None:
    payload = {"items": [{"prepared_id": "ausente"}], "paper_size": "A4"}
    assert client.post("/api/sheets/generate", json=payload).status_code == 404
    assert client.get("/api/sheets/media/../sheets.json").status_code == 404


def test_manual_sheet_respects_quantity_and_landscape_orientation(client: TestClient) -> None:
    item = prepared_art(client, "manual.png", "button_44mm")
    response = client.post("/api/sheets/generate", json={
        "items": [{"prepared_id": item["id"], "quantity": 5}],
        "paper_size": "A5",
        "orientation": "landscape",
        "fill_mode": "manual",
        "margin_mm": 4.0,
        "gap_mm": 2.0,
        "dpi": 150,
        "show_cut_guides": False,
    })
    assert response.status_code == 201, response.text
    sheet = response.json()
    assert sheet["orientation"] == "landscape"
    assert sheet["fill_mode"] == "manual"
    assert sheet["dpi"] == 150
    assert sheet["total_pieces"] == 5
    assert sheet["pages"][0]["width_mm"] == 210.0
    assert sheet["pages"][0]["height_mm"] == 148.0
