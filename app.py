#!/usr/bin/env python3
"""Local web app wrapper for Magenta RealTime 2 mrt2_small BGM generation."""

from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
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

SAFE_PROMPT = re.compile(r"^[\w\s.,:;!?()\-+'\"/&@#%\[\]]{1,240}$", re.UNICODE)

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


def newest_audio_file(search_dir: pathlib.Path, since: float) -> pathlib.Path | None:
    if not search_dir.exists():
        return None
    candidates: list[pathlib.Path] = []
    for ext in ("*.wav", "*.mp3", "*.flac", "*.aiff"):
        candidates.extend(search_dir.glob(ext))
    candidates = [p for p in candidates if p.stat().st_mtime >= since - 2]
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
                "magentaHome": str(magenta_home(env)),
                "samples": SAMPLE_PROMPTS,
            }
            json_response(self, 200, payload)
            return
        if parsed.path.startswith("/generated/"):
            return super().do_GET()
        if parsed.path in ("/", "/index.html"):
            self.path = "/static/index.html"
            return super().do_GET()
        return super().do_GET()

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/generate":
            json_response(self, 404, {"error": "not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        except Exception as exc:
            json_response(self, 400, {"error": f"invalid JSON: {exc}"})
            return

        prompt = str(payload.get("prompt", "")).strip()
        if not SAFE_PROMPT.match(prompt):
            json_response(self, 400, {"error": "Prompt must be 1–240 safe characters."})
            return

        mrt_bin = find_cli()
        if not mrt_bin:
            json_response(self, 503, {
                "error": "mrt CLI not found. Install with: uv pip install 'magenta-rt[mlx]'",
                "hint": "Run the README setup, then restart this app from the activated venv.",
            })
            return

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
            "--duration", str(DURATION_SECONDS),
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
            json_response(self, 504, {"error": "generation timed out", "output": exc.stdout or ""})
            return

        if proc.returncode != 0:
            json_response(self, 500, {
                "error": f"mrt exited with code {proc.returncode}",
                "command": " ".join(cmd),
                "output": proc.stdout[-6000:],
            })
            return

        source = newest_audio_file(output_dir, started)
        if source is None:
            json_response(self, 500, {
                "error": "generation finished, but no new audio file was found",
                "searched": str(output_dir),
                "output": proc.stdout[-6000:],
            })
            return

        safe_slug = re.sub(r"[^a-zA-Z0-9]+", "-", prompt.lower()).strip("-")[:42] or "coding-bgm"
        dest = GENERATED_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}-{safe_slug}{source.suffix}"
        shutil.copy2(source, dest)
        json_response(self, 200, {
            "ok": True,
            "prompt": prompt,
            "model": MODEL_NAME,
            "durationSeconds": DURATION_SECONDS,
            "audioUrl": f"/generated/{dest.name}",
            "fileName": dest.name,
            "command": " ".join(cmd),
            "output": proc.stdout[-3000:],
        })


if __name__ == "__main__":
    os.chdir(ROOT)
    print(f"MRT2 Coding BGM Studio → http://{HOST}:{PORT}")
    print(f"Model: {MODEL_NAME} | Duration: {DURATION_SECONDS}s")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
