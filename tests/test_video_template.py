from __future__ import annotations

import json
import math
import struct
import subprocess
import wave
from pathlib import Path

import httpx
import imageio_ffmpeg
import pytest
from PIL import Image

from backend.providers.video.template_overlay import (
    render_channel_overlay_png,
    render_static_stickers_png,
    render_subscribe_animation,
    render_thumbnail_images,
)
from backend.schemas import StickerItem, VideoTemplateConfig


def _create_tone_wav(
    path: Path,
    duration_sec: float = 2.0,
    freq_hz: float = 440.0,
    amplitude: int = 8000,
    sample_rate: int = 16000,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = int(duration_sec * sample_rate)
    samples = bytearray()
    for i in range(total_frames):
        val = int(amplitude * math.sin(2.0 * math.pi * freq_hz * (i / sample_rate)))
        samples.extend(struct.pack("<h", max(-32768, min(32767, val))))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(samples))


def _create_test_mp4(
    ffmpeg_exe: str,
    path: Path,
    width: int,
    height: int,
    duration_sec: float = 2.0,
    color: str = "dodgerblue",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_exe,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={width}x{height}:d={duration_sec}:r=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def _create_test_png(path: Path, width: int = 1600, height: int = 900, color: tuple[int, int, int] = (240, 180, 40)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (width, height), color).save(path, format="PNG")


async def _wait_for_job(client: httpx.AsyncClient, job_id: str) -> dict:
    async with client.stream("GET", f"/api/jobs/{job_id}/events") as resp:
        assert resp.status_code == 200
        last_event: dict = {}
        async for line in resp.aiter_lines():
            if not line.startswith("data: "):
                continue
            last_event = json.loads(line[6:])
            if last_event.get("status") in {"completed", "failed", "cancelled"}:
                break
        return last_event


@pytest.mark.asyncio
async def test_step2_intro_text_limit_and_synthesis(client: httpx.AsyncClient) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    created = (await client.post("/api/projects", json={"title": "Intro TTS Test"})).json()
    pid = created["id"]

    await client.patch(f"/api/projects/{pid}", json={"story_text": "Một câu chuyện ngắn."})

    # > 100 words rejected on PATCH and POST /narrator/generate
    too_long = " ".join(["từ"] * 101)
    bad_patch = await client.patch(f"/api/projects/{pid}", json={"intro_text": too_long})
    assert bad_patch.status_code == 422
    assert bad_patch.json()["error_code"] == "INTRO_TEXT_TOO_LONG"

    bad_gen = await client.post(
        f"/api/projects/{pid}/narrator/generate",
        json={"engine": "piper", "voice": "ngoc_huyen", "speed": 1.0, "intro_text": too_long},
    )
    assert bad_gen.status_code == 422
    assert bad_gen.json()["error_code"] == "INTRO_TEXT_TOO_LONG"

    # Mock piper provider to avoid downloading real voice weights in unit tests
    tts_manager = app.state.tts_manager  # type: ignore[attr-defined]
    piper = tts_manager.get_provider("piper")
    orig_ensure = piper.ensure_model
    orig_load = piper.load
    orig_synth = piper.synthesize_chunk

    async def fake_ensure(*args, **kwargs):  # type: ignore[no-untyped-def]
        return None

    def fake_load(voice: str) -> None:
        piper._loaded = True  # type: ignore[attr-defined]

    def fake_synth(text: str, out_wav: Path, voice: str, speed: float, options: dict) -> float:
        _create_tone_wav(out_wav, duration_sec=1.2, freq_hz=520.0)
        return 1.2

    piper.ensure_model = fake_ensure  # type: ignore[method-assign]
    piper.load = fake_load  # type: ignore[method-assign]
    piper.synthesize_chunk = fake_synth  # type: ignore[method-assign]

    try:
        gen_resp = await client.post(
            f"/api/projects/{pid}/narrator/generate",
            json={
                "engine": "piper",
                "voice": "ngoc_huyen",
                "speed": 1.0,
                "intro_text": "Chào mừng bạn đến với kênh Milky.",
            },
        )
        assert gen_resp.status_code == 202
        ev = await _wait_for_job(client, gen_resp.json()["job_id"])
        assert ev["status"] == "completed"
        assert ev["result"]["intro_audio_duration_sec"] > 0

        intro_audio_resp = await client.get(f"/api/projects/{pid}/narrator/intro-audio")
        assert intro_audio_resp.status_code == 200
        assert "audio/wav" in intro_audio_resp.headers["content-type"]

        # Clearing intro_text removes stale intro_narration.wav
        gen_clear = await client.post(
            f"/api/projects/{pid}/narrator/generate",
            json={"engine": "piper", "voice": "ngoc_huyen", "speed": 1.0, "intro_text": ""},
        )
        assert gen_clear.status_code == 202
        ev2 = await _wait_for_job(client, gen_clear.json()["job_id"])
        assert ev2["status"] == "completed"
        assert ev2["result"]["intro_audio_path"] is None

        gone_resp = await client.get(f"/api/projects/{pid}/narrator/intro-audio")
        assert gone_resp.status_code == 404
    finally:
        piper.ensure_model = orig_ensure  # type: ignore[method-assign]
        piper.load = orig_load  # type: ignore[method-assign]
        piper.synthesize_chunk = orig_synth  # type: ignore[method-assign]


@pytest.mark.asyncio
async def test_thumbnail_and_bgm_endpoints_and_validation(
    client: httpx.AsyncClient, tmp_path: Path
) -> None:
    created = (await client.post("/api/projects", json={"title": "Media Upload Test"})).json()
    pid = created["id"]

    thumb_src = tmp_path / "thumb.png"
    _create_test_png(thumb_src, width=1080, height=1920)
    up_thumb = await client.post(
        f"/api/projects/{pid}/video/thumbnail",
        files={"file": ("thumb.png", thumb_src.read_bytes(), "image/png")},
    )
    assert up_thumb.status_code == 200
    t_data = up_thumb.json()
    assert t_data["present"] is True
    assert t_data["width"] == 1280
    assert t_data["height"] == 720

    export_resp = await client.get(f"/api/projects/{pid}/video/thumbnail/export")
    assert export_resp.status_code == 200
    exported_img_path = tmp_path / "exported.jpg"
    exported_img_path.write_bytes(export_resp.content)
    with Image.open(exported_img_path) as im:
        assert im.size == (1280, 720)

    bgm_src = tmp_path / "bgm.wav"
    _create_tone_wav(bgm_src, duration_sec=3.0, freq_hz=220.0, amplitude=4000)
    up_bgm = await client.post(
        f"/api/projects/{pid}/video/bgm",
        files={"file": ("bgm.wav", bgm_src.read_bytes(), "audio/wav")},
    )
    assert up_bgm.status_code == 200
    b_data = up_bgm.json()
    assert b_data["present"] is True
    assert b_data["duration_sec"] >= 2.8

    bgm_file_resp = await client.get(f"/api/projects/{pid}/video/bgm/file")
    assert bgm_file_resp.status_code == 200

    # BGM volume bounds 1..50 and intro duration 1..10
    bad_vol = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"video_template": {"enabled": True, "bgm_volume": 65}},
    )
    assert bad_vol.status_code == 422

    bad_intro = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"video_template": {"enabled": True, "thumbnail_intro_sec": 12.0}},
    )
    assert bad_intro.status_code == 422

    del_thumb = await client.delete(f"/api/projects/{pid}/video/thumbnail")
    assert del_thumb.status_code == 200
    assert del_thumb.json()["present"] is False

    del_bgm = await client.delete(f"/api/projects/{pid}/video/bgm")
    assert del_bgm.status_code == 200
    assert del_bgm.json()["present"] is False


def test_pillow_overlays_vietnamese_wrap_and_english_subscribe(tmp_path: Path) -> None:
    assets_dir = Path(__file__).resolve().parents[1] / "assets"
    cfg = VideoTemplateConfig(
        enabled=True,
        channel_name="Milky không muốn đi làm — Chuyện văn phòng mỗi ngày cùng bạn",
        channel_font_size=56,
        subscribe_style="state_toggle",
    )
    ch_png = render_channel_overlay_png(cfg, tmp_path / "channel.png", assets_dir=assets_dir)
    assert ch_png is not None and ch_png.exists()
    with Image.open(ch_png) as im:
        assert im.size == (1920, 1080)
        assert im.mode == "RGBA"
        # Ensure non-empty pixels exist in top-left quadrant
        alpha = im.crop((0, 0, 960, 400)).getchannel("A")
        assert alpha.getbbox() is not None

    sub_res = render_subscribe_animation(cfg, tmp_path, assets_dir=assets_dir, cycle_dur_sec=1.0, fps=15)
    assert sub_res is not None
    frames_dir, box_w, box_h = sub_res
    frames = sorted(frames_dir.glob("frame_*.png"))
    assert len(frames) == 15
    with Image.open(frames[0]) as f0:
        assert f0.size == (box_w, box_h)

    thumb_src = tmp_path / "src.png"
    _create_test_png(thumb_src, 800, 1200)
    out_1280 = tmp_path / "out_1280.jpg"
    out_1920 = tmp_path / "out_1920.png"
    render_thumbnail_images(thumb_src, out_1280, out_1920, fit_mode="contain_blur", blur_strength=20)
    with Image.open(out_1280) as t1:
        assert t1.size == (1280, 720)
    with Image.open(out_1920) as t2:
        assert t2.size == (1920, 1080)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dims", "bg_fill", "video_dur", "main_audio_dur", "bgm_start_mode"),
    [
        ((540, 960), "blur", 1.5, 3.0, "from_start"),
        ((600, 600), "black", 1.5, 2.5, "after_intro"),
        ((640, 480), "blur", 5.0, 2.2, "from_start"),
    ],
)
async def test_video_template_end_to_end_render(
    client: httpx.AsyncClient,
    tmp_path: Path,
    dims: tuple[int, int],
    bg_fill: str,
    video_dur: float,
    main_audio_dur: float,
    bgm_start_mode: str,
) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    created = (await client.post("/api/projects", json={"title": f"Tpl {dims[0]}x{dims[1]}"})).json()
    pid = created["id"]

    # Create background video, thumbnail, intro voice-over, main narration, and BGM
    bg_file = tmp_path / f"bg_{dims[0]}x{dims[1]}.mp4"
    _create_test_mp4(ffmpeg_exe, bg_file, width=dims[0], height=dims[1], duration_sec=video_dur)
    up_bg = await client.post(
        f"/api/projects/{pid}/video/background",
        files={"file": (bg_file.name, bg_file.read_bytes(), "video/mp4")},
    )
    assert up_bg.status_code == 200

    thumb_file = tmp_path / "thumb.png"
    _create_test_png(thumb_file, width=1280, height=720)
    up_thumb = await client.post(
        f"/api/projects/{pid}/video/thumbnail",
        files={"file": ("thumb.png", thumb_file.read_bytes(), "image/png")},
    )
    assert up_thumb.status_code == 200

    bgm_file = tmp_path / "bgm.wav"
    _create_tone_wav(bgm_file, duration_sec=2.0, freq_hz=261.6, amplitude=3000)
    up_bgm = await client.post(
        f"/api/projects/{pid}/video/bgm",
        files={"file": ("bgm.wav", bgm_file.read_bytes(), "audio/wav")},
    )
    assert up_bgm.status_code == 200

    proj_dir = app.state.storage.ensure_project_dir(pid)  # type: ignore[attr-defined]
    main_wav = proj_dir / "narration.wav"
    intro_wav = proj_dir / "intro_narration.wav"
    _create_tone_wav(main_wav, duration_sec=main_audio_dur, freq_hz=440.0, amplitude=9000)
    _create_tone_wav(intro_wav, duration_sec=1.2, freq_hz=660.0, amplitude=9000)

    await client.patch(
        f"/api/projects/{pid}",
        json={
            "audio_path": str(main_wav),
            "audio_duration_sec": main_audio_dur,
            "intro_text": "Chào mừng đến với kênh Milky.",
            "intro_audio_path": str(intro_wav),
            "intro_audio_duration_sec": 1.2,
        },
    )

    tpl_payload = {
        "enabled": True,
        "channel_name": "Milky không muốn đi làm",
        "bg_fill_mode": bg_fill,
        "subscribe_style": "state_toggle",
        "thumbnail_intro_enabled": True,
        "thumbnail_intro_sec": 1.5,
        "bgm_volume": 20,
        "bgm_start_mode": bgm_start_mode,
    }
    render_resp = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"export_preset": "youtube_16_9", "video_template": tpl_payload},
    )
    assert render_resp.status_code == 202
    ev = await _wait_for_job(client, render_resp.json()["job_id"])
    assert ev["status"] == "completed", f"Render failed: {ev}"
    res = ev["result"]
    assert res["width"] == 1920
    assert res["height"] == 1080
    assert res["effective_intro_sec"] == pytest.approx(1.5, abs=0.1)

    expected_total = 1.5 + main_audio_dur
    assert res["duration_sec"] == pytest.approx(expected_total, abs=0.35)

    # Verify 0 black-frame seams via blackdetect
    out_mp4 = Path(res["output_path"])
    assert out_mp4.exists()
    bd = subprocess.run(
        [
            ffmpeg_exe,
            "-hide_banner",
            "-i",
            str(out_mp4),
            "-vf",
            "blackdetect=d=0.05:pix_th=0.10",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    assert "black_start" not in (bd.stderr or "")

    # Verify Report includes 1280x720 thumbnail download URL
    report = (await client.get(f"/api/projects/{pid}/report")).json()
    assert report["output_video"]["output_thumbnail_download_url"] == f"/api/projects/{pid}/video/thumbnail/export?download=true"


@pytest.mark.asyncio
async def test_channel_presets_persistence(client: httpx.AsyncClient) -> None:
    presets = [
        {
            "id": "ch_1",
            "channel_name": "Milky không muốn đi làm",
            "bg_fill_mode": "blur",
            "channel_position": "top_left",
            "channel_font_size": 48,
            "channel_text_color": "#FFFFFF",
            "channel_stroke_color": "#000000",
            "subscribe_style": "state_toggle",
        }
    ]
    put_resp = await client.put("/api/preferences/channel_presets", json={"value": presets})
    assert put_resp.status_code == 200

    get_resp = await client.get("/api/preferences/channel_presets")
    assert get_resp.status_code == 200
    assert get_resp.json()["value"][0]["channel_name"] == "Milky không muốn đi làm"


def test_unified_sticker_pillow_shapes_fonts_and_transforms(tmp_path: Path) -> None:
    assets_dir = Path(__file__).resolve().parents[1] / "assets"
    stickers_dir = tmp_path / "stickers"
    stickers_dir.mkdir(parents=True, exist_ok=True)

    # Default StickerItem properties: width_pct = 20.0 (1/5 canvas), opacity = 1.0, rotation = 0.0, mirror = False
    default_st = StickerItem(id="s0", kind="text", text="MÂY MÂY AUDIO")
    assert default_st.width_pct == 20.0
    assert default_st.opacity == 1.0
    assert default_st.rotation == 0.0
    assert default_st.mirror is False

    # Transparent PNG image sticker
    cat_png = stickers_dir / "cat.png"
    img = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    for x in range(40, 160):
        for y in range(40, 160):
            img.putpixel((x, y), (255, 120, 160, 255))
    img.save(cat_png, format="PNG")

    stickers = [
        StickerItem(id="s1", kind="text", x_pct=17, y_pct=12, text="MÂY MÂY AUDIO", font_family="baloo2", shape="pill"),
        StickerItem(id="s2", kind="text", x_pct=83, y_pct=12, text="CHÚC NGHE VUI VẺ", font_family="nunito", shape="rounded_rect"),
        StickerItem(id="s3", kind="text", x_pct=17, y_pct=50, text="LIKE & SUB", font_family="patrick_hand", shape="circle", rotation=15, opacity=0.85),
        StickerItem(id="s4", kind="text", x_pct=83, y_pct=50, text="TRUYỆN ĐÊM", font_family="playfair", shape="none"),
        StickerItem(id="s5", kind="image", x_pct=17, y_pct=82, asset_filename="cat.png", mirror=True, rotation=-10, opacity=0.9),
    ]
    out_png = render_static_stickers_png(stickers, stickers_dir, tmp_path / "static_stickers.png", assets_dir=assets_dir)
    assert out_png is not None and out_png.exists()
    with Image.open(out_png) as composed:
        assert composed.size == (1920, 1080)
        assert composed.mode == "RGBA"
        assert composed.getchannel("A").getbbox() is not None


@pytest.mark.asyncio
async def test_stickers_upload_solid_gif_render_and_brand_preset(
    client: httpx.AsyncClient, tmp_path: Path
) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    created = (await client.post("/api/projects", json={"title": "Sticker Render Test"})).json()
    pid = created["id"]

    # Create 9:16 vertical background video + narration audio
    bg_file = tmp_path / "vertical.mp4"
    _create_test_mp4(ffmpeg_exe, bg_file, width=540, height=960, duration_sec=1.5)
    assert (
        await client.post(
            f"/api/projects/{pid}/video/background",
            files={"file": ("vertical.mp4", bg_file.read_bytes(), "video/mp4")},
        )
    ).status_code == 200

    proj_dir = app.state.storage.ensure_project_dir(pid)  # type: ignore[attr-defined]
    main_wav = proj_dir / "narration.wav"
    _create_tone_wav(main_wav, duration_sec=2.0, freq_hz=440.0, amplitude=8000)
    await client.patch(
        f"/api/projects/{pid}",
        json={"audio_path": str(main_wav), "audio_duration_sec": 2.0},
    )

    # Create & upload a transparent animated GIF sticker (2 frames)
    gif_path = tmp_path / "anim.gif"
    f1 = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    f2 = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
    for x in range(20, 100):
        for y in range(20, 100):
            f1.putpixel((x, y), (255, 80, 120, 255))
            f2.putpixel((x, y), (80, 180, 255, 255))
    f1.save(gif_path, format="GIF", save_all=True, append_images=[f2], duration=200, loop=0)

    up_gif = await client.post(
        f"/api/projects/{pid}/video/stickers/upload",
        files={"file": ("anim.gif", gif_path.read_bytes(), "image/gif")},
    )
    assert up_gif.status_code == 200
    gif_asset = up_gif.json()["asset_filename"]
    assert up_gif.json()["kind"] == "gif"

    # Reject > 8 stickers
    too_many = [StickerItem(id=f"s{i}", kind="text", text=f"T{i}").model_dump() for i in range(9)]
    bad_tpl = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"video_template": {"enabled": True, "stickers": too_many}},
    )
    assert bad_tpl.status_code == 422

    # Valid solid-color background + text sticker + animated GIF sticker (with mirror, rotation, opacity)
    tpl_payload = {
        "enabled": True,
        "bg_fill_mode": "solid",
        "bg_solid_color": "#FDE4EA",
        "subscribe_style": "pulse",
        "stickers": [
            StickerItem(id="s_txt", kind="text", x_pct=17, y_pct=14, text="MÂY MÂY AUDIO", font_family="baloo2", shape="pill").model_dump(),
            StickerItem(id="s_gif", kind="gif", x_pct=17, y_pct=78, asset_filename=gif_asset, mirror=True, rotation=10, opacity=0.85).model_dump(),
        ],
    }

    # Auto-save PATCH persistence check
    patch_resp = await client.patch(f"/api/projects/{pid}", json={"video_template": tpl_payload})
    assert patch_resp.status_code == 200
    assert len(patch_resp.json()["video_template"]["stickers"]) == 2

    # Save Brand Preset and apply to a brand-new project (verifies GIF asset copy)
    save_bp = await client.post(
        "/api/channel-presets",
        json={"name": "Mây Mây Brand", "project_id": pid, "template": tpl_payload},
    )
    assert save_bp.status_code == 200
    bp_id = save_bp.json()["preset"]["id"]

    pid2 = (await client.post("/api/projects", json={"title": "Project 2"})).json()["id"]
    apply_bp = await client.post(f"/api/projects/{pid2}/channel-presets/{bp_id}/apply")
    assert apply_bp.status_code == 200
    assert (await client.get(f"/api/projects/{pid2}/video/stickers/{gif_asset}")).status_code == 200

    # Render end-to-end with solid background + text sticker + animated GIF sticker
    render_resp = await client.post(
        f"/api/projects/{pid}/video/render",
        json={"export_preset": "youtube_16_9", "video_template": tpl_payload},
    )
    assert render_resp.status_code == 202
    ev = await _wait_for_job(client, render_resp.json()["job_id"])
    assert ev["status"] == "completed", f"Render failed: {ev}"
    assert ev["result"]["width"] == 1920
    assert ev["result"]["height"] == 1080
