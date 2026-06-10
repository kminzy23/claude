"""④ 장면 감지 — PySceneDetect ContentDetector."""
from scenedetect import ContentDetector, detect

from .. import config, jobs


def _fmt_tc(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def run(ctx: dict) -> None:
    job_id = ctx["job_id"]
    threshold = ctx.get("scene_threshold") or config.SCENE_THRESHOLD
    ctx["scene_threshold"] = threshold
    scene_list = detect(str(ctx["input_path"]), ContentDetector(threshold=threshold))

    scenes = [
        {
            "scene_no": i + 1,
            "start_sec": round(start.get_seconds(), 3),
            "end_sec": round(end.get_seconds(), 3),
        }
        for i, (start, end) in enumerate(scene_list)
    ]

    if not scenes:
        jobs.add_warning(job_id, "장면 전환이 감지되지 않아 전체를 단일 장면으로 처리합니다")
        scenes = [{"scene_no": 1, "start_sec": 0.0, "end_sec": round(ctx["duration_sec"], 3)}]

    if len(scenes) > config.MAX_SCENES:
        jobs.add_warning(
            job_id,
            f"장면 수({len(scenes)})가 상한(MAX_SCENES={config.MAX_SCENES})을 초과해 "
            f"앞 {config.MAX_SCENES}개만 분석합니다",
        )
        scenes = scenes[: config.MAX_SCENES]

    for s in scenes:
        s["start"] = _fmt_tc(s["start_sec"])
        s["end"] = _fmt_tc(s["end_sec"])

    ctx["scenes"] = scenes
