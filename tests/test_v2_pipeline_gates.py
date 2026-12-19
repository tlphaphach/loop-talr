from __future__ import annotations

import threading
from pathlib import Path

import httpx
import pytest


@pytest.mark.asyncio
async def test_pipeline_hitl_gate_and_full_auto(client: httpx.AsyncClient, tmp_path: Path) -> None:
    app = client._test_app  # type: ignore[attr-defined]
    channels_repo = app.state.channels_repo
    episodes_repo = app.state.episodes_repo
    pipeline = app.state.pipeline_engine

    class _Chunk:
        def __init__(self, text: str, done: bool = False):
            self.text = text
            self.done = done
            self.prompt_tokens = 10
            self.completion_tokens = 20
            self.model = "mock-gemma"

    class _MockLLM:
        async def generate_story_stream(self, *args, **kwargs):
            yield _Chunk("Ngày xửa ngày xưa ở một ngôi làng nhỏ.", done=False)
            yield _Chunk("", done=True)

        async def unload(self):
            pass

    class _MockTTS:
        async def synthesize_full(self, *, project_id, storage, output_filename="narration.wav", **kwargs):
            out = storage.ensure_project_dir(project_id) / output_filename
            out.write_bytes(b"RIFFmockwav")
            return {"audio_path": str(out), "duration_sec": 12.5, "chunks_total": 1}

        def unload_all(self):
            pass

    class _MockRenderRes:
        preset = "youtube_16_9"
        width = 1920
        height = 1080
        duration_sec = 12.5
        file_size_bytes = 12345
        loop_count = 2
        output_thumbnail_path = None

    class _MockVideo:
        async def render(self, *, output_path: Path, **kwargs):
            output_path.write_bytes(b"mockmp4data")
            return _MockRenderRes()

    pipeline.llm_provider = _MockLLM()
    pipeline.tts_manager = _MockTTS()
    pipeline.video_composer = _MockVideo()

    ch = await channels_repo.create({"name": "Gate Channel", "gate_policy": "review_after_story"})
    ep = await episodes_repo.create(ch["id"], "Gate Ep", prompt_text="Test prompt", channel_defaults=ch)

    ev = threading.Event()
    res1 = await pipeline.execute_stage(
        episode_id=ep["id"], stage_name="story", attempt=1, trace_id="tr_story", cancel_event=ev
    )
    assert res1["awaiting_approval"] == "story"
    ep_after_story = await episodes_repo.get(ep["id"])
    assert ep_after_story is not None
    assert ep_after_story["status"] == "awaiting_approval"

    res2 = await pipeline.execute_stage(
        episode_id=ep["id"], stage_name="narrator", attempt=1, trace_id="tr_tts", cancel_event=ev
    )
    assert res2["next_stage"] == "render"

    res3 = await pipeline.execute_stage(
        episode_id=ep["id"], stage_name="render", attempt=1, trace_id="tr_ren", cancel_event=ev
    )
    assert res3["next_stage"] == "package"

    res4 = await pipeline.execute_stage(
        episode_id=ep["id"], stage_name="package", attempt=1, trace_id="tr_pkg", cancel_event=ev
    )
    assert res4["next_stage"] is None
    final_ep = await episodes_repo.get(ep["id"])
    assert final_ep is not None
    assert final_ep["status"] == "completed"
    assert final_ep["delivery_path"] is not None
    assert (Path(final_ep["delivery_path"]) / "video.mp4").exists()
    assert (Path(final_ep["delivery_path"]) / "metadata.json").exists()
