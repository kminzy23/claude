"""무음 구간 감지 — ffmpeg silencedetect 필터로 추출된 오디오를 분석."""
import re
import subprocess

from .. import config

_START_RE = re.compile(r"silence_start:\s*(-?[\d.]+)")
_END_RE = re.compile(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)")


def _fmt_tc(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def run(ctx: dict) -> None:
    audio_path = ctx["audio_path"]
    noise = config.SILENCE_NOISE_DB
    min_dur = config.SILENCE_MIN_DUR

    proc = subprocess.run(
        ["ffmpeg", "-i", str(audio_path),
         "-af", f"silencedetect=noise={noise}:d={min_dur}",
         "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    # silencedetect 결과는 stderr로 출력됨. start/end가 줄 순서대로 번갈아 나옴.
    text = proc.stderr or ""

    segments = []
    pending_start = None
    for line in text.splitlines():
        sm = _START_RE.search(line)
        if sm:
            pending_start = max(0.0, float(sm.group(1)))
            continue
        em = _END_RE.search(line)
        if em and pending_start is not None:
            end = float(em.group(1))
            duration = float(em.group(2))
            start = round(pending_start, 3)
            segments.append({
                "start_sec": start,
                "end_sec": round(end, 3),
                "duration_sec": round(duration, 3),
                "start": _fmt_tc(start),
                "end": _fmt_tc(end),
            })
            pending_start = None

    # 영상 끝까지 무음이 이어져 silence_end가 없는 경우, duration 정보로 마감
    if pending_start is not None:
        end = ctx.get("duration_sec", pending_start)
        if end > pending_start:
            segments.append({
                "start_sec": round(pending_start, 3),
                "end_sec": round(end, 3),
                "duration_sec": round(end - pending_start, 3),
                "start": _fmt_tc(pending_start),
                "end": _fmt_tc(end),
            })

    ctx["silence"] = {
        "noise_db": noise,
        "min_duration_sec": min_dur,
        "count": len(segments),
        "total_sec": round(sum(s["duration_sec"] for s in segments), 3),
        "segments": segments,
    }
