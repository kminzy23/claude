"""① 오디오 추출 — 16kHz mono 64kbps mp3 (Whisper API 25MB 제한 대응)."""
import subprocess


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-5:]
        raise RuntimeError(f"{cmd[0]} 실패 (code {proc.returncode}): " + " / ".join(tail))
    return proc


def probe_duration(input_path) -> float:
    proc = _run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(input_path),
    ])
    return float(proc.stdout.strip())


def run(ctx: dict) -> None:
    input_path = ctx["input_path"]
    audio_path = ctx["job_dir"] / "audio.mp3"
    _run([
        "ffmpeg", "-y", "-i", str(input_path),
        "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k",
        str(audio_path),
    ])
    if not audio_path.exists() or audio_path.stat().st_size == 0:
        raise RuntimeError("오디오 추출 결과 파일이 비어 있습니다 (영상에 오디오 트랙이 없을 수 있음)")
    ctx["audio_path"] = audio_path
    ctx["duration_sec"] = probe_duration(input_path)
