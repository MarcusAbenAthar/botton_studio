from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.services.enhancement import EnhancementService


def upload_test_art(client: TestClient, image: Image.Image, name: str = "personagem.png") -> dict:
    buf = BytesIO()
    image.save(buf, format="PNG")
    res = client.post("/api/arts/upload", files=[("files", (name, buf.getvalue(), "image/png"))])
    assert res.status_code == 201
    return res.json()[0]


def test_enhance_status_and_upscale_creates_linked_high_res_art(client: TestClient, tmp_path: Path) -> None:
    project = client.post("/api/projects", json={"name": "Projeto IA"}).json()
    img = Image.new("RGBA", (64, 48), (20, 90, 160, 255))
    ImageDraw.Draw(img).rectangle((16, 10, 48, 40), fill=(240, 180, 60, 255))
    art = upload_test_art(client, img, "mini.png")
    assert client.post(f"/api/projects/{project['id']}/arts", data={"art_ids": art["id"]}).status_code == 200

    status = client.get("/api/arts/enhance/status")
    assert status.status_code == 200
    assert status.json()["ai_ready"] is True

    res = client.post(f"/api/arts/{art['id']}/enhance", json={"scale": 2, "sharpen": True, "replace_original": False})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["engine"] == "realesrgan_onnx"
    assert body["previous_width"] == 64 and body["previous_height"] == 48
    assert body["new_width"] == 128 and body["new_height"] == 96
    enhanced_art = body["art"]
    assert enhanced_art["id"] != art["id"]
    assert enhanced_art["project_ids"] == [project["id"]]
    assert "(IA 2x)" in enhanced_art["original_name"]
    assert (tmp_path / "library" / "originals" / enhanced_art["filename"]).is_file()


def test_enhance_falls_back_gracefully_without_onnx_model(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(EnhancementService, "_find_model", lambda self, spec: None)
    monkeypatch.setattr(EnhancementService, "_download_model", lambda self, spec: None)

    img = Image.new("RGB", (40, 40), (120, 80, 200))
    art = upload_test_art(client, img, "fallback.png")
    res = client.post(f"/api/arts/{art['id']}/enhance", json={"scale": 4, "replace_original": True})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["engine"] == "pillow_hq"
    assert body["art"]["id"] == art["id"]
    assert (body["new_width"], body["new_height"]) == (160, 160)


def test_smart_crop_presets_and_bleed_edge_extend(client: TestClient, tmp_path: Path) -> None:
    # Cria arte ampla com personagem concentrado na esquerda/topo sobre fundo branco.
    img = Image.new("RGB", (400, 200), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((30, 15, 130, 120), fill=(35, 95, 175))
    draw.rectangle((45, 35, 115, 70), fill=(250, 210, 150))
    art = upload_test_art(client, img, "assimetrica.png")

    smart = client.get(f"/api/preparation/smart-crop?art_id={art['id']}&format_id=button_44mm")
    assert smart.status_code == 200, smart.text
    data = smart.json()
    assert data["recommend_upscale"] is True
    assert data["recommended_scale"] in (2, 4)
    presets = {item["id"]: item for item in data["presets"]}
    assert set(presets) == {"best", "portrait", "fit_inside"}
    # O sujeito está à esquerda, então o melhor recorte deve deslocar offset_x_norm para a esquerda (< 0).
    assert presets["best"]["frame"]["offset_x_norm"] < -0.2
    assert presets["fit_inside"]["frame"]["scale"] < 1.0
    assert presets["fit_inside"]["bleed_fill"] == "edge_extend"

    # Aplica fit_inside com bleed_fill='edge_extend' e verifica que a sangria recebe cor da imagem em vez de cinza neutro.
    colored = Image.new("RGB", (300, 300), (20, 140, 90))
    colored_art = upload_test_art(client, colored, "verde.png")
    saved = client.put("/api/preparation/frame", json={
        "art_id": colored_art["id"],
        "format_id": "button_44mm",
        "offset_x_norm": 0.0,
        "offset_y_norm": 0.0,
        "scale": 0.5,
        "rotation_deg": 0.0,
        "bleed_fill": "edge_extend",
        "sharpen": True,
    })
    assert saved.status_code == 200, saved.text
    item = saved.json()["item"]
    assert item["bleed_fill"] == "edge_extend"
    assert item["sharpen"] is True
    assert item["has_exposed_area"] is True
    with Image.open(tmp_path / "prepared" / "images" / item["image_filename"]) as out:
        corner = out.convert("RGB").getpixel((2, 2))
        assert corner[1] > corner[0] * 2


def test_preparation_run_uses_smart_portrait_crop_and_auto_ai(client: TestClient) -> None:
    # Arte vertical com detalhes/rosto concentrados no topo deve preservar o topo automaticamente.
    tall = Image.new("RGB", (300, 600), (245, 245, 245))
    draw = ImageDraw.Draw(tall)
    draw.ellipse((90, 40, 210, 160), fill=(210, 80, 70))
    draw.rectangle((100, 180, 200, 520), fill=(40, 60, 120))
    art = upload_test_art(client, tall, "retrato_vertical.png")

    res = client.post("/api/preparation/run", json={"art_ids": [art["id"]], "format_id": "button_44mm", "auto_enhance": True})
    assert res.status_code == 201, res.text
    item = res.json()[0]
    assert item["frame"]["offset_y_norm"] < -0.5
    # DPI honesto: pixel gerado pela IA não vira detalhe real. O DPI após IA
    # sobe, mas o original continua abaixo de 300 e o aviso permanece.
    assert item["ai_upscale_factor"] in (2, 4)
    assert item["ai_effective_dpi"] >= 300.0
    assert item["original_effective_dpi"] < 300.0
    assert item["low_resolution"] is True
    assert "pixel" in item["warning"]


def test_circular_subject_scale_keeps_subject_inside_safe_circle() -> None:
    # Assunto largo: no quadrado final caberia com zoom 1.45, mas os cantos
    # sairiam do círculo seguro; o zoom precisa cair até a diagonal caber.
    scale = EnhancementService.circular_subject_scale(
        subj_w_px=400, subj_h_px=200, min_scale=1.0,
        safe_diameter_px=450, desired_scale=1.45,
    )
    diagonal = (400**2 + 200**2) ** 0.5
    assert scale * diagonal <= 450 * 0.98 + 1e-6
    assert scale < 1.45
    # Assunto pequeno não é limitado.
    assert EnhancementService.circular_subject_scale(50, 50, 1.0, 450, 1.45) == 1.45


def test_model_integrity_rejects_tampered_file(client: TestClient, tmp_path: Path, monkeypatch) -> None:
    from app.core.config import settings
    from app.services.enhancement import MODELS
    from app.services.storage import DiskStorage

    # Isola também o caminho reserva, que pode ter modelo válido na máquina.
    monkeypatch.setattr(settings, "storage_dir", tmp_path)

    service = EnhancementService(DiskStorage(tmp_path))
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    fake = models_dir / MODELS["anime"].filename
    fake.write_bytes(b"x" * 200_000)  # tamanho ok, hash errado
    assert service._find_model(MODELS["anime"]) is None
    assert not fake.exists()  # descartado, nunca executado


def test_enhance_job_reports_progress_and_result(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(EnhancementService, "_find_model", lambda self, spec: None)
    monkeypatch.setattr(EnhancementService, "_download_model", lambda self, spec: None)
    art = upload_test_art(client, Image.new("RGB", (40, 40), (10, 20, 30)), "job.png")
    created = client.post(f"/api/arts/{art['id']}/enhance/jobs", json={"scale": 2, "model": "photo"})
    assert created.status_code == 202, created.text
    job_id = created.json()["id"]
    job = {}
    for _ in range(100):
        job = client.get(f"/api/arts/enhance/jobs/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
    assert job["status"] == "done", job
    assert job["progress"] == 100
    assert job["result"]["new_width"] == 80
    assert job["result"]["engine"] == "pillow_hq"
    assert client.get("/api/arts/enhance/jobs/inexistente").status_code == 404


def test_classify_art_type_distinguishes_flat_illustration_from_photo_noise() -> None:
    flat = Image.new("RGB", (128, 128), (240, 240, 240))
    ImageDraw.Draw(flat).ellipse((24, 24, 104, 104), fill=(200, 60, 60))
    assert EnhancementService.classify_art_type(flat) == "anime"
    import random
    rng = random.Random(42)
    noisy = Image.new("RGB", (128, 128))
    noisy.putdata([(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(128 * 128)])
    assert EnhancementService.classify_art_type(noisy) == "photo"
