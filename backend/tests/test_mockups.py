from io import BytesIO
import json
from pathlib import Path
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from PIL import Image

def upload_art(client: TestClient, name: str = "mockup.png", size: tuple[int, int] = (120, 80)) -> dict:
    buffer = BytesIO()
    Image.new("RGB", size, (110, 150, 190)).save(buffer, format="PNG")
    response = client.post("/api/arts/upload", files=[("files", (name, buffer.getvalue(), "image/png"))])
    assert response.status_code == 201
    return response.json()[0]


def test_generate_and_filter_circular_mockup(client: TestClient, tmp_path: Path) -> None:
    art = upload_art(client, size=(240, 180))
    prepared = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": "button_44mm"})
    assert prepared.status_code == 201
    response = client.post("/api/mockups/generate", json={
        "art_ids": [art["id"]], "format_id": "button_44mm", "style": "studio_pin_duo",
    })
    assert response.status_code == 201
    mockup = response.json()[0]
    assert mockup["shape"] == "circular"
    assert mockup["style"] == "studio_pin_duo"
    assert mockup["width_mm"] == mockup["height_mm"] == 44
    assert mockup["width_px"] == mockup["height_px"]
    assert mockup["canvas_width_px"] == 1100
    assert mockup["canvas_height_px"] == 850
    assert (tmp_path / "mockups" / "mockups.json").is_file()
    with Image.open(tmp_path / "mockups" / "images" / mockup["image_filename"]) as image:
        assert image.format == "WEBP"
        assert image.size == (1100, 850)
        assert image.mode == "RGB"
        assert all(abs(actual - expected) <= 3 for actual, expected in zip(image.getpixel((8, 8)), (246, 247, 249)))
        rear_surface = image.crop((700, 80, 1040, 430))
        color_count = rear_surface.getcolors(maxcolors=4096)
        assert color_count is None or len(color_count) > 20
    assert client.get(mockup["image_url"]).status_code == 200
    assert "?v=" in mockup["image_url"]
    assert [item["id"] for item in client.get(f"/api/mockups?art_id={art['id']}").json()] == [mockup["id"]]
    assert client.get("/api/mockups?project_id=missing").json() == []
    single = client.post("/api/mockups/generate", json={"art_ids": [art["id"]], "format_id": "button_44mm", "style": "studio_single"})
    assert single.status_code == 201
    assert single.json()[0]["style"] == "studio_single"
    assert (tmp_path / "mockups" / "images" / single.json()[0]["image_filename"]).read_bytes() != (tmp_path / "mockups" / "images" / mockup["image_filename"]).read_bytes()


def test_generate_rectangular_mockup_and_filter_project(client: TestClient, tmp_path: Path) -> None:
    project = client.post("/api/projects", json={"name": "Projeto de mockup"}).json()
    art = upload_art(client, size=(180, 240))
    client.post(f"/api/projects/{project['id']}/arts", data={"art_ids": art["id"]})
    fmt = client.post("/api/preparation/formats", json={
        "name": "Retângulo 50 por 80", "shape": "rectangular", "width_mm": 50,
        "height_mm": 80, "bleed_mm": 2, "safe_margin_mm": 3, "dpi": 300,
    }).json()
    response = client.post("/api/mockups/generate", json={
        "art_ids": [art["id"]], "project_id": project["id"], "format_id": fmt["id"], "style": "matte_soft",
    })
    assert response.status_code == 201
    mockup = response.json()[0]
    assert mockup["shape"] == "rectangular"
    assert mockup["project_id"] == project["id"]
    assert mockup["format_id"] == fmt["id"]
    assert mockup["style"] == "matte_soft"
    assert mockup["width_px"] / mockup["height_px"] == 50 / 80
    listed = client.get(f"/api/mockups?project_id={project['id']}").json()
    assert [item["id"] for item in listed] == [mockup["id"]]
    assert (tmp_path / "mockups" / "styles.json").is_file()


def test_rejects_unknown_mockup_style(client: TestClient) -> None:
    art = upload_art(client)
    response = client.post("/api/mockups/generate", json={"art_ids": [art["id"]], "style": "glossy_3d"})
    assert response.status_code == 422


def test_reads_legacy_mockup_metadata_and_migrates_existing_style_presets(client: TestClient, tmp_path: Path) -> None:
    mockup_dir = tmp_path / "mockups"
    mockup_dir.mkdir()
    (mockup_dir / "images").mkdir()
    (mockup_dir / "styles.json").write_text(json.dumps({
        "studio_clean": {"name": "Estúdio clean", "background": [241, 243, 241], "surface": [232, 235, 233], "gloss": 28, "shadow": 105},
        "matte_soft": {"name": "Fosco suave", "background": [239, 236, 230], "surface": [223, 219, 211], "gloss": 10, "shadow": 78},
    }), encoding="utf-8")
    (mockup_dir / "mockups.json").write_text(json.dumps([{
        "id": "legacy", "art_id": "art", "art_name": "arte.png", "format_id": "button_44mm",
        "format_name": "Botton circular 44 mm", "project_id": None, "style": "studio_clean",
        "shape": "circular", "width_mm": 44, "height_mm": 44, "width_px": 600, "height_px": 600,
        "canvas_width_px": 1100, "canvas_height_px": 850, "image_filename": "legacy.webp",
        "image_url": "/api/mockups/media/legacy.webp", "created_at": datetime.now(UTC).isoformat(),
    }]), encoding="utf-8")

    response = client.get("/api/mockups")
    assert response.status_code == 200
    assert response.json()[0]["style"] == "studio_clean"
    migrated = json.loads((mockup_dir / "styles.json").read_text(encoding="utf-8"))
    assert migrated["studio_pin_duo"]["dome"] > 0


def test_mockup_uses_the_latest_saved_frame_and_prepared_image(client: TestClient, monkeypatch, tmp_path: Path) -> None:
    from app.services.mockups import MockupService

    art = upload_art(client, size=(800, 800))
    transform = {"offset_x_norm": 0.13, "offset_y_norm": -0.19, "scale": 0.4, "rotation_deg": 23}
    saved = client.put("/api/preparation/frame", json={"art_id": art["id"], "format_id": "button_44mm", **transform})
    assert saved.status_code == 200
    regenerated = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": "button_44mm"})
    assert regenerated.status_code == 201
    prepared_item = regenerated.json()[0]
    expected_path = tmp_path / "prepared" / "images" / prepared_item["image_filename"]
    captured = []
    original_render = MockupService._render

    def capture_render(service, cut_art, format_record, style):
        captured.append(cut_art.copy())
        return original_render(service, cut_art, format_record, style)

    monkeypatch.setattr(MockupService, "_render", capture_render)
    response = client.post("/api/mockups/generate", json={"art_ids": [art["id"]], "format_id": "button_44mm", "style": "studio_single"})
    assert response.status_code == 201
    assert len(captured) == 1
    with Image.open(expected_path) as expected:
        assert captured[0].convert("RGBA").tobytes() == expected.convert("RGBA").tobytes()
    reopened = client.get(f"/api/preparation/frame?art_id={art['id']}&format_id=button_44mm")
    assert {key: reopened.json()[key] for key in transform} == transform


def test_mockup_creates_missing_preparation_before_rendering(client: TestClient, tmp_path: Path, monkeypatch) -> None:
    from app.services.mockups import MockupService

    art = upload_art(client, size=(90, 120))
    captured = []
    original_render = MockupService._render

    def capture_render(service, cut_art, format_record, style):
        captured.append(cut_art.size)
        return original_render(service, cut_art, format_record, style)

    monkeypatch.setattr(MockupService, "_render", capture_render)
    generated = client.post("/api/mockups/generate", json={"art_ids": [art["id"]], "format_id": "button_44mm", "style": "studio_single"})
    assert generated.status_code == 201
    prepared = client.get(f"/api/preparation/items?art_id={art['id']}").json()
    assert prepared
    assert captured == [(prepared[0]["cut_area"]["width_px"], prepared[0]["cut_area"]["height_px"])]
    assert (tmp_path / "prepared" / "images" / prepared[0]["image_filename"]).is_file()


def test_circular_mockup_replaces_template_art_and_uses_prepared_bleed(client: TestClient, tmp_path: Path) -> None:
    template_dir = tmp_path / "mockup_bases"
    template_dir.mkdir(parents=True)
    # A foto de teste tem arte antiga vermelha na face e no anel; o render deve substituí-la.
    template = Image.new("RGB", (1100, 850), (238, 238, 238))
    from PIL import ImageDraw
    draw = ImageDraw.Draw(template)
    draw.ellipse((315, 277, 684, 629), fill=(180, 20, 30))
    draw.ellipse((483, 223, 755, 456), fill=(70, 70, 70))
    draw.ellipse((503, 245, 735, 432), fill=(220, 220, 220))
    template.save(template_dir / "bottom_template.png")

    buffer = BytesIO()
    Image.new("RGB", (240, 240), (20, 190, 75)).save(buffer, format="PNG")
    art_response = client.post("/api/arts/upload", files=[("files", ("verde.png", buffer.getvalue(), "image/png"))])
    assert art_response.status_code == 201
    art = art_response.json()[0]
    generated = client.post("/api/mockups/generate", json={
        "art_ids": [art["id"]], "format_id": "button_44mm", "style": "studio_pin_duo",
    })
    assert generated.status_code == 201
    record = generated.json()[0]
    with Image.open(tmp_path / "mockups" / "images" / record["image_filename"]) as result:
        # Centro da face recebe a arte atual, enquanto o fundo fotográfico do template permanece.
        face_pixel = result.getpixel((494, 450))
        bleed_pixel = result.getpixel((320, 450))
        overlap_pixel = result.getpixel((490, 300))
        background_pixel = result.getpixel((8, 8))
        assert face_pixel[1] > face_pixel[0] * 1.5
        assert bleed_pixel[1] > bleed_pixel[0] * 1.3
        assert overlap_pixel[1] > overlap_pixel[0] * 1.3
        assert background_pixel != (180, 20, 30)


def test_mockup_renderer_reuses_existing_route_and_maps_final_face() -> None:
    from app.main import app
    from app.services.mockups import MockupService
    from app.schemas.preparation import FormatRecord

    routes = [route for route in app.routes if getattr(route, "path", None) == "/api/mockups/generate"]
    assert len(routes) == 1
    fmt = FormatRecord.model_validate({
        "id": "button_44mm", "name": "Botton circular 44 mm", "shape": "circular",
        "width_mm": 44, "height_mm": 44, "bleed_mm": 5, "safe_margin_mm": 3, "dpi": 300,
        "is_default": True, "created_at": datetime.now(UTC), "updated_at": datetime.now(UTC),
    })
    cut_art = Image.new("RGB", (100, 100), (20, 180, 70))
    from PIL import ImageDraw
    ImageDraw.Draw(cut_art).rectangle((10, 10, 89, 89), fill=(220, 40, 30))
    face = MockupService._final_face(cut_art, fmt)
    assert face.size == (81, 81)
    assert face.getpixel((face.width // 2, face.height // 2)) == (220, 40, 30)


def test_auto_fill_art_fills_border_background_but_preserves_interior_white() -> None:
    from app.services.mockups import MockupService
    from PIL import ImageDraw

    art = Image.new("RGBA", (120, 120), (255, 255, 255, 255))
    draw = ImageDraw.Draw(art)
    draw.rectangle((25, 25, 95, 95), fill=(30, 80, 160, 255))
    draw.rectangle((48, 48, 72, 72), fill=(255, 255, 255, 255))

    filled = MockupService._auto_fill_art(art, (40, 90, 150))
    assert filled.getpixel((5, 5))[:3] == (40, 90, 150)
    assert filled.getpixel((60, 60))[:3] == (255, 255, 255)
