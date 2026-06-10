"""⑥ 메타데이터 통합 — metadata.json 생성."""
import json
from datetime import datetime, timezone

from .. import jobs


def run(ctx: dict) -> None:
    job = jobs.get_job(ctx["job_id"])
    metadata = {
        "video": {
            "filename": ctx["filename"],
            "duration_sec": round(ctx["duration_sec"], 3),
            "processed_at": datetime.now(timezone.utc).isoformat(),
        },
        "models": {
            "transcription": ctx.get("whisper_model"),
            "gpt": ctx.get("gpt_model"),
        },
        "subtitles": {
            "original_srt": "original.srt",
            "corrected_srt": "corrected.srt",
            "entry_count": len(ctx["entries"]),
        },
        "scene_detection": {
            "threshold": ctx.get("scene_threshold"),
            "scene_count": len(ctx["scenes"]),
        },
        "silence": ctx.get("silence"),
        "scenes": ctx["scenes"],
        "pipeline": {
            # merge 단계는 이 코드가 실행되는 시점엔 아직 "running"이므로 "done"으로 표기
            "steps": [
                {
                    "name": s["name"],
                    "status": "done" if s["name"] == "merge" else s["status"],
                    "elapsed_sec": s["elapsed_sec"],
                }
                for s in job["steps"]
            ],
            "warnings": job["warnings"],
        },
    }
    metadata_path = ctx["job_dir"] / "metadata.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx["metadata_path"] = metadata_path
