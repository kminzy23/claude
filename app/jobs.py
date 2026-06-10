"""잡 상태 관리 (서버 메모리, 단일 프로세스 전제)."""
import copy
import threading
import uuid
from datetime import datetime, timezone

STEPS = [
    ("audio", "오디오 추출"),
    ("silence", "무음 구간 감지"),
    ("whisper", "Whisper 자막 생성"),
    ("correct", "GPT 자막 교정"),
    ("scenes", "장면 감지"),
    ("analyze", "장면별 GPT 분석"),
    ("merge", "메타데이터 통합"),
]

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def create_job(filename: str) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _jobs[job_id] = {
            "job_id": job_id,
            "filename": filename,
            "status": "queued",  # queued | running | done | error
            "created_at": datetime.now(timezone.utc).isoformat(),
            "error": None,
            "warnings": [],
            "steps": [
                {"name": name, "label": label, "status": "pending", "elapsed_sec": None}
                for name, label in STEPS
            ],
        }
    return job_id


def get_job(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return copy.deepcopy(job) if job else None


def set_status(job_id: str, status: str, error: str | None = None) -> None:
    with _lock:
        job = _jobs[job_id]
        job["status"] = status
        if error is not None:
            job["error"] = error


def set_step(job_id: str, name: str, status: str, elapsed_sec: float | None = None) -> None:
    with _lock:
        for step in _jobs[job_id]["steps"]:
            if step["name"] == name:
                step["status"] = status
                if elapsed_sec is not None:
                    step["elapsed_sec"] = round(elapsed_sec, 1)
                break


def add_warning(job_id: str, message: str) -> None:
    with _lock:
        _jobs[job_id]["warnings"].append(message)
