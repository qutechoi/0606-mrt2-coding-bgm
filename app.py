#!/usr/bin/env python3
"""Local web app wrapper for Magenta RealTime 2 mrt2_small BGM generation."""

from __future__ import annotations

import json
import os
import pathlib
import posixpath
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
GENERATED_DIR = ROOT / "generated"
GENERATED_DIR.mkdir(exist_ok=True)

HOST = os.environ.get("MRT2_HOST", "127.0.0.1")
PORT = int(os.environ.get("MRT2_PORT", "8765"))
MODEL_NAME = os.environ.get("MRT2_MODEL", "mrt2_small")
DURATION_SECONDS = float(os.environ.get("MRT2_DURATION", "10.0"))
COMMAND_TIMEOUT_SECONDS = int(os.environ.get("MRT2_TIMEOUT", "900"))

MIN_DURATION_SECONDS = 5.0
MAX_DURATION_SECONDS = float(os.environ.get("MRT2_MAX_DURATION", "120"))

MAX_BODY_BYTES = 64 * 1024  # /api/generate 요청 본문 상한 (Content-Length 신뢰 방지)
OUTPUT_TAIL_CHARS = 6000  # 응답에 싣는 CLI 출력 꼬리 길이
SLUG_MAX_LEN = 42  # 생성 파일명 slug 최대 길이
MTIME_BUFFER_SECONDS = 2.0  # 파일시스템 mtime 해상도 대비 버퍼

# 화이트리스트 검증. \s 대신 스페이스/탭만 허용해 개행을 차단하고,
# $ 대신 \Z를 써서 끝의 개행이 매치를 통과하지 못하게 한다.
SAFE_PROMPT = re.compile(r"^[\w .,:;!?()\-+'\"/&@#%\[\]\t]{1,240}\Z")

# 생성 직렬화: 출력이 공유 디렉토리에 떨어지고 "가장 최근 파일"을 고르는 구조라
# 동시 생성 시 서로의 결과물을 가져갈 수 있다. 모델 추론은 어차피 머신을 독점한다.
GENERATION_LOCK = threading.Lock()

SAMPLE_PROMPTS = [
    "lofi coding beat with soft piano and warm vinyl texture",
    "ambient synth pads for deep focus programming, gentle pulse",
    "minimal upbeat electronic loop for morning coding sprint",
]


def magenta_home(env: dict[str, str]) -> pathlib.Path:
    base = env.get("MAGENTA_HOME")
    if base:
        return pathlib.Path(base).expanduser() / "magenta-rt-v2"
    return pathlib.Path.home() / "Documents" / "Magenta" / "magenta-rt-v2"


def find_cli() -> str | None:
    configured = os.environ.get("MRT2_MRT_BIN")
    if configured:
        return configured
    return shutil.which("mrt")


def validate_prompt(raw: Any) -> tuple[str | None, str]:
    """요청 페이로드의 prompt를 검증한다. 실패 시 (None, 에러 메시지)를 반환한다."""
    if not isinstance(raw, str):
        return None, "prompt must be a string"
    prompt = raw.strip()
    if prompt.startswith("-"):
        # CLI 옵션처럼 해석될 여지(argument injection)를 원천 차단한다.
        return None, "Prompt must not start with '-'."
    if not SAFE_PROMPT.match(prompt):
        return None, "Prompt must be 1–240 safe characters."
    return prompt, ""


def validate_duration(raw: Any) -> tuple[float | None, str]:
    """요청 페이로드의 duration(초)을 검증한다. 생략 시 서버 기본값을 쓴다."""
    if raw is None:
        return DURATION_SECONDS, ""
    # bool은 int의 서브클래스라 명시적으로 먼저 거른다 (true → 1.0초 방지)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None, "duration must be a number (seconds)"
    duration = float(raw)
    if not (MIN_DURATION_SECONDS <= duration <= MAX_DURATION_SECONDS):
        return None, (
            f"duration must be between {MIN_DURATION_SECONDS:g} and {MAX_DURATION_SECONDS:g} seconds"
        )
    return duration, ""


def newest_audio_file(search_dir: pathlib.Path, since: float) -> pathlib.Path | None:
    if not search_dir.exists():
        return None
    candidates: list[pathlib.Path] = []
    for ext in ("*.wav", "*.mp3", "*.flac", "*.aiff"):
        candidates.extend(search_dir.glob(ext))
    candidates = [p for p in candidates if p.stat().st_mtime >= since - MTIME_BUFFER_SECONDS]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def json_response(handler: SimpleHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


class Handler(SimpleHTTPRequestHandler):
    server_version = "MRT2CodingBGM/0.1"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # cwd 대신 ROOT를 명시 — 어디서 실행하든 서빙 기준 디렉토리가 흔들리지 않는다.
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/status":
            mrt_bin = find_cli()
            env = os.environ.copy()
            payload = {
                "ok": True,
                "mrtFound": bool(mrt_bin),
                "mrtBin": mrt_bin,
                "model": MODEL_NAME,
                "durationSeconds": DURATION_SECONDS,
                "minDurationSeconds": MIN_DURATION_SECONDS,
                "maxDurationSeconds": MAX_DURATION_SECONDS,
                "magentaHome": str(magenta_home(env)),
                "samples": SAMPLE_PROMPTS,
            }
            json_response(self, 200, payload)
            return
        if parsed.path in ("/", "/index.html"):
            self.path = "/static/index.html"
            return super().do_GET()
        # 정적 서빙은 화이트리스트 경로만 허용한다. 인코딩된 ".."가 접두사 검사를
        # 우회하지 못하도록 unquote + normpath로 정규화한 뒤 비교한다.
        # 그 외 경로(소스 코드, .git 등)는 전부 404.
        clean = posixpath.normpath(urllib.parse.unquote(parsed.path))
        if clean.startswith(("/static/", "/generated/")):
            return super().do_GET()
        json_response(self, 404, {"error": "not found"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/generate":
            json_response(self, 404, {"error": "not found"})
            return

        # Content-Length를 검증 없이 신뢰하면 거대한 값으로 메모리를 고갈시킬 수 있다.
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            json_response(self, 400, {"error": "invalid Content-Length"})
            return
        if length < 0:
            json_response(self, 400, {"error": "invalid Content-Length"})
            return
        if length > MAX_BODY_BYTES:
            json_response(self, 413, {"error": f"body too large (max {MAX_BODY_BYTES} bytes)"})
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception as exc:
            json_response(self, 400, {"error": f"invalid JSON: {exc}"})
            return

        prompt, prompt_error = validate_prompt(payload.get("prompt", ""))
        if prompt is None:
            json_response(self, 400, {"error": prompt_error})
            return

        duration, duration_error = validate_duration(payload.get("duration"))
        if duration is None:
            json_response(self, 400, {"error": duration_error})
            return

        mrt_bin = find_cli()
        if not mrt_bin:
            json_response(self, 503, {
                "error": "mrt CLI not found. Install with: uv pip install 'magenta-rt[mlx]'",
                "hint": "Run the README setup, then restart this app from the activated venv.",
            })
            return

        # 생성 중 새 요청은 대기시키지 않고 409로 즉시 알린다 (UI는 버튼도 비활성화함).
        if not GENERATION_LOCK.acquire(blocking=False):
            json_response(self, 409, {"error": "another generation is already in progress"})
            return
        try:
            self._run_generation(prompt, mrt_bin, duration)
        finally:
            GENERATION_LOCK.release()

    def _run_generation(self, prompt: str, mrt_bin: str, duration: float) -> None:
        env = os.environ.copy()
        env.setdefault("PYTHONUNBUFFERED", "1")
        output_dir = magenta_home(env) / "outputs"
        output_dir.mkdir(parents=True, exist_ok=True)
        started = time.time()
        cmd = [
            mrt_bin,
            "mlx",
            "generate",
            "--prompt", prompt,
            "--duration", str(duration),
            "--model", MODEL_NAME,
        ]

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(ROOT),
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=COMMAND_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            partial = exc.stdout
            if isinstance(partial, bytes):  # TimeoutExpired는 text 모드에서도 bytes일 수 있다
                partial = partial.decode("utf-8", "replace")
            json_response(self, 504, {"error": "generation timed out", "output": partial or ""})
            return

        if proc.returncode != 0:
            json_response(self, 500, {
                "error": f"mrt exited with code {proc.returncode}",
                "command": " ".join(cmd),
                "output": proc.stdout[-OUTPUT_TAIL_CHARS:],
            })
            return

        source = newest_audio_file(output_dir, started)
        if source is None:
            json_response(self, 500, {
                "error": "generation finished, but no new audio file was found",
                "searched": str(output_dir),
                "output": proc.stdout[-OUTPUT_TAIL_CHARS:],
            })
            return

        safe_slug = re.sub(r"[^a-zA-Z0-9]+", "-", prompt.lower()).strip("-")[:SLUG_MAX_LEN] or "coding-bgm"
        dest = GENERATED_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{safe_slug}{source.suffix}"
        shutil.copy2(source, dest)
        json_response(self, 200, {
            "ok": True,
            "prompt": prompt,
            "model": MODEL_NAME,
            "durationSeconds": duration,
            "audioUrl": f"/generated/{dest.name}",
            "fileName": dest.name,
            "command": " ".join(cmd),
            "output": proc.stdout[-OUTPUT_TAIL_CHARS:],
        })


if __name__ == "__main__":
    print(f"MRT2 Coding BGM Studio → http://{HOST}:{PORT}")
    print(f"Model: {MODEL_NAME} | Duration: {DURATION_SECONDS}s")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
