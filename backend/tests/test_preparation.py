from io import BytesIO
import json
from pathlib import Path

import pytest
from pytest import approx
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.services.geometry import mm_to_px
from app.services.storage import DiskStorage, get_storage


@pytest.fixture
def client(tmp_path: Path):
    app.dependency_overrides[get_storage] = lambda: DiskStorage(tmp_path)
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def make_png(size: tuple[int, int]) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, (100, 140, 180)).save(buffer, format="PNG")
    return buffer.getvalue()


def upload_art(client: TestClient, name: str = "arte.png", size: tuple[int, int] = (120, 80)) -> dict:
    response = client.post("/api/arts/upload", files=[("files", (name, make_png(size), "image/png"))])
    assert response.status_code == 201
    return response.json()[0]


def test_default_formats_and_mm_to_px(client: TestClient) -> None:
    response = client.get("/api/preparation/formats")
    assert response.status_code == 200
    formats = {item["id"]: item for item in response.json()}
    assert formats["button_44mm"]["shape"] == "circular"
    assert formats["button_44mm"]["width_mm"] == 44
    assert formats["button_44mm"]["bleed_mm"] == 5
    assert formats["button_44mm"]["safe_margin_mm"] == 3
    assert formats["square_50mm"]["bleed_mm"] == 4  # sangria segura p/ corte manual (instalações novas)
    assert formats["square_50mm"]["width_mm"] == 50
    assert formats["square_50mm"]["height_mm"] == 50
    assert mm_to_px(54, 300) == round((54 / 25.4) * 300)


def test_create_edit_list_and_delete_custom_formats(client: TestClient) -> None:
    circular = client.post("/api/preparation/formats", json={
        "name": "Circular personalizado", "shape": "circular", "width_mm": 40,
        "bleed_mm": 4, "safe_margin_mm": 2, "dpi": 300,
    })
    assert circular.status_code == 201
    circular_format = circular.json()
    assert circular_format["height_mm"] == 40
    assert circular_format["is_default"] is False

    updated = client.put(f"/api/preparation/formats/{circular_format['id']}", json={"name": "Circular 40 mm", "bleed_mm": 5})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Circular 40 mm"
    assert updated.json()["bleed_mm"] == 5
    resized = client.put(f"/api/preparation/formats/{circular_format['id']}", json={"width_mm": 42})
    assert resized.status_code == 200
    assert resized.json()["height_mm"] == 42

    rectangular = client.post("/api/preparation/formats", json={
        "name": "Retangular 50 × 80", "shape": "rectangular", "width_mm": 50,
        "height_mm": 80, "bleed_mm": 2.5, "safe_margin_mm": 3, "dpi": 300,
    })
    assert rectangular.status_code == 201
    assert len(client.get("/api/preparation/formats").json()) == 4
    assert client.delete(f"/api/preparation/formats/{circular_format['id']}").status_code == 204
    assert client.delete("/api/preparation/formats/button_44mm").status_code == 409
    remaining = [item["id"] for item in client.get("/api/preparation/formats").json()]
    assert circular_format["id"] not in remaining
    assert rectangular.json()["id"] in remaining


def test_rejects_invalid_format_geometry(client: TestClient) -> None:
    response = client.post("/api/preparation/formats", json={
        "name": "Margem inválida", "shape": "circular", "width_mm": 40,
        "bleed_mm": 2, "safe_margin_mm": 20, "dpi": 300,
    })
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("format_id", "shape", "expected_size"),
    [("button_44mm", "circular", (638, 638)), ("square_50mm", "rectangular", (685, 685))],
)
def test_prepares_center_cover_and_guides_with_resolution_warning(
    client: TestClient,
    tmp_path: Path,
    format_id: str,
    shape: str,
    expected_size: tuple[int, int],
) -> None:
    art = upload_art(client, size=(120, 80))
    response = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": format_id})
    assert response.status_code == 201
    item = response.json()[0]
    assert item["shape"] == shape
    assert item["cut_area"]["width_px"] == expected_size[0]
    assert item["cut_area"]["height_px"] == expected_size[1]
    assert item["final_area"]["width_mm"] == (44 if format_id == "button_44mm" else 50)
    assert item["safe_area"]["width_mm"] == (38 if format_id == "button_44mm" else 44)
    assert item["low_resolution"] is True
    assert item["warning"]

    prepared_file = tmp_path / "prepared" / "images" / item["image_filename"]
    guides_file = tmp_path / "prepared" / "images" / item["guides_filename"]
    with Image.open(prepared_file) as prepared:
        assert prepared.size == expected_size
        assert prepared.info["dpi"] == approx((300.0, 300.0), abs=0.01)
    with Image.open(guides_file) as guides:
        assert guides.size == expected_size
    assert client.get(item["image_url"]).status_code == 200
    assert client.get(item["guides_url"]).status_code == 200
    assert "DPI" in item["warning"]


def test_preparation_uses_project_default_and_can_filter_results(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Projeto quadrado", "default_format": "square_50mm"}).json()
    art = upload_art(client)
    client.post(f"/api/projects/{project['id']}/arts", data={"art_ids": art["id"]})

    response = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "project_id": project["id"]})
    assert response.status_code == 201
    assert response.json()[0]["format_id"] == "square_50mm"
    assert response.json()[0]["project_id"] == project["id"]
    assert len(client.get(f"/api/preparation/items?project_id={project['id']}").json()) == 1
    assert len(client.get(f"/api/preparation/items?art_id={art['id']}").json()) == 1


def test_run_rejects_art_not_linked_to_requested_project(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Projeto"}).json()
    art = upload_art(client)
    response = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "project_id": project["id"]})
    assert response.status_code == 422


def test_saves_manual_frame_reprocesses_and_resets_to_automatic(client: TestClient, tmp_path: Path) -> None:
    art = upload_art(client, size=(120, 80))
    payload = {
        "art_id": art["id"], "format_id": "button_44mm", "offset_x_norm": 0.25,
        "offset_y_norm": -0.2, "scale": 1.8, "rotation_deg": 30,
    }
    saved = client.put("/api/preparation/frame", json=payload)
    assert saved.status_code == 200
    frame = saved.json()["frame"]
    item = saved.json()["item"]
    assert frame["scale"] == 1.8
    assert frame["rotation_deg"] == 30
    assert item["frame"]["scale"] == 1.8
    assert item["low_resolution"] is True
    assert item["effective_dpi"] < item["dpi"]
    assert (tmp_path / "prepared" / "frames.json").is_file()
    frames = json.loads((tmp_path / "prepared" / "frames.json").read_text(encoding="utf-8"))
    stored = next(frame for frame in frames if frame["art_id"] == art["id"])
    assert stored["offset_x_norm"] == 0.25
    assert stored["offset_y_norm"] == -0.2
    assert stored["scale"] == 1.8
    assert stored["rotation_deg"] == 30
    with Image.open(tmp_path / "prepared" / "images" / item["image_filename"]) as prepared:
        assert prepared.size == (638, 638)
        corner = prepared.convert("RGB").getpixel((0, 0))
        assert min(corner) > 0

    loaded = client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=button_44mm").json()
    assert loaded["offset_x_norm"] == payload["offset_x_norm"]
    assert loaded["offset_y_norm"] == payload["offset_y_norm"]
    assert loaded["scale"] == 1.8
    assert loaded["rotation_deg"] == 30
    rerun = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": "button_44mm"})
    assert rerun.status_code == 201
    assert rerun.json()[0]["frame"]["offset_x_norm"] == payload["offset_x_norm"]
    assert rerun.json()[0]["frame"]["offset_y_norm"] == payload["offset_y_norm"]
    assert rerun.json()[0]["frame"]["scale"] == 1.8
    assert rerun.json()[0]["frame"]["rotation_deg"] == 30
    latest = client.get(f"/api/preparation/items?art_id={art['id']}").json()[0]
    assert latest["frame"] == {key: payload[key] for key in ("offset_x_norm", "offset_y_norm", "scale", "rotation_deg")}

    reset = client.put("/api/preparation/frame", json={**payload, "reset": True})
    assert reset.status_code == 200
    assert reset.json()["frame"]["scale"] == 1
    assert reset.json()["frame"]["rotation_deg"] == 0
    assert reset.json()["frame"]["offset_x_norm"] == 0
    assert reset.json()["item"]["frame"]["scale"] == 1
    assert client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=button_44mm").json()["scale"] == 1


def test_reduced_scale_preserves_frame_and_fills_exposed_cut_area(client: TestClient, tmp_path: Path) -> None:
    art = upload_art(client, size=(800, 800))
    transform = {"offset_x_norm": 0.17, "offset_y_norm": -0.23, "scale": 0.4, "rotation_deg": 17}
    response = client.put("/api/preparation/frame", json={"art_id": art["id"], "format_id": "button_44mm", **transform})

    assert response.status_code == 200
    frame = response.json()["frame"]
    item = response.json()["item"]
    assert {key: frame[key] for key in transform} == transform
    assert {key: item["frame"][key] for key in transform} == transform
    assert item["has_exposed_area"] is True
    assert item["coverage_warning"]
    frames = json.loads((tmp_path / "prepared" / "frames.json").read_text(encoding="utf-8"))
    persisted = next(record for record in frames if record["art_id"] == art["id"])
    assert {key: persisted[key] for key in transform} == transform
    with Image.open(tmp_path / "prepared" / "images" / item["image_filename"]) as prepared:
        assert prepared.size == (638, 638)
        assert prepared.convert("RGB").getpixel((0, 0)) == (250, 250, 248)
    assert "?v=" in item["image_url"]
    assert "?v=" in item["guides_url"]


def test_reads_preparations_saved_before_frame_editor(client: TestClient, tmp_path: Path) -> None:
    art = upload_art(client)
    item = client.post("/api/preparation/run", json={"art_ids": [art["id"]]}).json()[0]
    item_path = tmp_path / "prepared" / "items" / f"{item['id']}.json"
    stored = item_path.read_text(encoding="utf-8")
    legacy = json.loads(stored)
    legacy.pop("frame")
    legacy.pop("effective_dpi")
    item_path.write_text(json.dumps(legacy), encoding="utf-8")

    response = client.get(f"/api/preparation/items?art_id={art['id']}")
    assert response.status_code == 200
    assert response.json()[0]["effective_dpi"] == item["dpi"]
    assert response.json()[0]["frame"]["scale"] == 1


def test_frame_is_scoped_by_project_and_format(client: TestClient) -> None:
    project = client.post("/api/projects", json={"name": "Projeto de enquadramento"}).json()
    second_project = client.post("/api/projects", json={"name": "Outro projeto"}).json()
    art = upload_art(client)
    client.post(f"/api/projects/{project['id']}/arts", data={"art_ids": art["id"]})
    client.post(f"/api/projects/{second_project['id']}/arts", data={"art_ids": art["id"]})
    response = client.put("/api/preparation/frame", json={
        "art_id": art["id"], "format_id": "square_50mm", "project_id": project["id"],
        "offset_x_norm": 0.1, "offset_y_norm": 0, "scale": 1.2, "rotation_deg": -90,
    })
    assert response.status_code == 200
    assert response.json()["frame"]["project_id"] == project["id"]
    assert client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=square_50mm&project_id={project['id']}").json()["rotation_deg"] == -90
    unscoped = client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=square_50mm")
    assert unscoped.status_code == 200
    assert unscoped.json()["project_id"] == project["id"]
    assert unscoped.json()["rotation_deg"] == -90

    second = client.put("/api/preparation/frame", json={
        "art_id": art["id"], "format_id": "square_50mm", "project_id": second_project["id"],
        "offset_x_norm": -0.2, "offset_y_norm": 0.15, "scale": 0.65, "rotation_deg": 45,
    })
    assert second.status_code == 200
    assert client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=square_50mm&project_id={second_project['id']}").json()["scale"] == 0.65
    ambiguous = client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=square_50mm")
    assert ambiguous.status_code == 409
    assert client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": "square_50mm"}).status_code == 409
