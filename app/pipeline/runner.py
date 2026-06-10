"""파이프라인 오케스트레이터 — 백그라운드 스레드에서 실행."""
import logging
import time

from .. import jobs
from . import (
    step1_audio,
    step2_whisper,
    step3_correct,
    step4_scenes,
    step5_analyze,
    step6_merge,
    step_silence,
)

logger = logging.getLogger(__name__)

PIPELINE = [
    ("audio", step1_audio.run),
    ("silence", step_silence.run),
    ("whisper", step2_whisper.run),
    ("correct", step3_correct.run),
    ("scenes", step4_scenes.run),
    ("analyze", step5_analyze.run),
    ("merge", step6_merge.run),
]

# 단계별 개발 게이트: 현재 활성화된 단계 수 (사용자 확인 후 하나씩 올림)
ENABLED_STEPS = 7


def run_pipeline(job_id: str, job_dir, input_path, filename: str,
                 scene_threshold: float | None = None,
                 whisper_model: str | None = None,
                 gpt_model: str | None = None) -> None:
    ctx = {
        "job_id": job_id,
        "job_dir": job_dir,
        "input_path": input_path,
        "filename": filename,
        "scene_threshold": scene_threshold,
        "whisper_model": whisper_model,
        "gpt_model": gpt_model,
    }
    jobs.set_status(job_id, "running")
    current = None
    try:
        for name, fn in PIPELINE[:ENABLED_STEPS]:
            current = name
            jobs.set_step(job_id, name, "running")
            t0 = time.monotonic()
            fn(ctx)
            jobs.set_step(job_id, name, "done", elapsed_sec=time.monotonic() - t0)
        jobs.set_status(job_id, "done")
    except Exception as e:  # noqa: BLE001
        logger.exception("파이프라인 실패 (job=%s, step=%s)", job_id, current)
        if current:
            jobs.set_step(job_id, current, "error")
        jobs.set_status(job_id, "error", error=f"[{current}] {e}")
