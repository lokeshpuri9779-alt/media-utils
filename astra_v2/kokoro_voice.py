"""Minimal, isolated Kokoro ONNX voice loader for caption-only rendering."""
from __future__ import annotations

import hashlib
import os
from functools import lru_cache
from pathlib import Path

import httpx

ASSET_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
MODEL_FILES = {
    "kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def ensure_voice_assets() -> Path:
    root = Path(os.environ.get("ASTRA_VOICE_CACHE", str(Path.home() / ".cache/astra-voice")))
    root.mkdir(parents=True, exist_ok=True)
    for name, expected in MODEL_FILES.items():
        target = root / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            continue
        partial = target.with_suffix(target.suffix + ".part")
        try:
            with httpx.Client(timeout=90, follow_redirects=True) as client:
                with client.stream("GET", ASSET_BASE + name) as response:
                    response.raise_for_status()
                    with partial.open("wb") as handle:
                        size = 0
                        for block in response.iter_bytes(1024 * 1024):
                            size += len(block)
                            if size > 400_000_000:
                                raise ValueError("Kokoro voice asset exceeds size limit")
                            handle.write(block)
            if hashlib.sha256(partial.read_bytes()).hexdigest() != expected:
                raise RuntimeError("Kokoro voice asset checksum mismatch")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    return root


@lru_cache(maxsize=1)
def voice_engine():
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    import onnxruntime as ort
    ort.disable_telemetry_events()
    from kokoro_onnx import Kokoro

    root = ensure_voice_assets()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(root / "kokoro-v1.0.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    return Kokoro.from_session(session, str(root / "voices-v1.0.bin"))
