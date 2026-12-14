"""Faz 6.3: yazgı-tts-1 + düzeltici için yerel ses servisi. OpenAI'nin /v1/audio/speech uç noktasıyla aynı biçimde çağrılır.

  metin ─► normalize.prepare() ─► yazgı-tts-1 (CPU) ─► sessizlik denetimi ─► (gerekirse hız) ─► mp3 veya wav

  - Uzun metin cümle sınırlarından en çok 450 karakterlik parçalara bölünür (E15'te denenen uzunluk); parçalar arasına 0,35 sn ara konur.
  - Denetim: bir parçada 2 sn'den uzun sessizlik varsa yalnız o parça başka tohumla en çok 2 kez daha denenir, en az sessizliği olan alınır.
    Sessizlik bırakmayan kısa atlamaları yakalamaz.
  - Model aynı anda tek parça üretir; istekler parça parça sıraya girer.
  - `instructions` (ton cümlesi) kabul edilir ama kullanılmaz: yazgı'da duygu ayarı yok.
  - Metinler hiçbir yere yazılmaz; günlükte yalnız uzunluk ve süreler var.
  - TTS_TOKEN (.env) doluysa her istekte `Authorization: Bearer ...` aranır. Dışarıya açmak (--host) token olmadan mümkün değildir.

Kullanım: uv run python tts/tts_server.py [--port 8000]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from normalize import prepare
from pydantic import BaseModel, Field
from quality import quiet_gaps

ROOT = Path(__file__).resolve().parents[1]
MODEL, RATE = "yazgi-tts-1", 24000
VOICES = {"yazgi-female-01": "female-01", "yazgi-male-04": "male-04"}
SEEDS = (2026, 2027, 2028)
MEDIA = {"mp3": "audio/mpeg", "wav": "audio/wav"}
LOCAL = ("127.0.0.1", "localhost", "::1")
PIECE, PAUSE = 450, 0.35


class SpeechRequest(BaseModel):
    input: str = Field(min_length=1, max_length=4096)
    voice: str = "yazgi-female-01"
    model: str = MODEL
    instructions: str | None = None
    speed: float = Field(1.0, ge=0.5, le=2.0)
    response_format: Literal["mp3", "wav"] = "mp3"


class Engine:
    def __init__(self, tts=None):
        if tts is None:
            from yazgi_tts import YazgiTTS
            tts = YazgiTTS(device="cpu")
            tts.say("Isınma cümlesi.", voice="female-01", seed=SEEDS[0])
        self.tts, self.lock = tts, threading.Lock()

    def _piece(self, text: str, voice: str) -> tuple[np.ndarray, float, int]:
        best = None
        for attempt, seed in enumerate(SEEDS, 1):
            audio = np.asarray(self.tts.say(text, voice=voice, seed=seed), dtype=np.float32)
            silence = sum(d for _, d in quiet_gaps(audio, RATE)) if len(audio) else float("inf")
            if best is None or silence < best[1]:
                best = (audio, silence)
            if not silence:
                break
        if not len(best[0]):
            raise RuntimeError("model boş ses üretti")
        return *best, attempt

    def speak(self, text: str, voice: str) -> tuple[np.ndarray, dict]:
        out, silence, attempts, redone, waited, made = [], 0.0, 1, 0, 0.0, 0.0
        for piece in pieces(prepare(text)):
            asked = time.perf_counter()
            with self.lock:
                start = time.perf_counter()
                audio, quiet, tries = self._piece(piece, voice)
                made += time.perf_counter() - start
            waited += start - asked
            out += [audio, np.zeros(int(PAUSE * RATE), np.float32)]
            silence, attempts, redone = silence + quiet, max(attempts, tries), redone + (tries > 1)
        return np.concatenate(out[:-1]), {"parca": len(out) // 2, "yenilenen": redone, "deneme": attempts, "kalan_sessizlik_sn": round(silence, 1),
                                          "bekleme_sn": round(waited, 2), "uretim_sn": round(made, 2)}


def pieces(text: str, limit: int = PIECE) -> list[str]:
    """Cümleleri `limit` karaktere kadar birleştirir. Rakamdan sonraki nokta (2. set) cümle sonu sayılmaz."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[^\W\d][.!?…])\s+", text.strip()):
        if out and len(out[-1]) + 1 + len(sentence) <= limit:
            out[-1] += " " + sentence
        else:
            out.append(sentence)
    return out


def encode(audio: np.ndarray, speed: float, fmt: str) -> bytes:
    tempo = ["-filter:a", f"atempo={speed}"] if speed != 1 else []
    codec = ["-b:a", "96k", "-f", "mp3"] if fmt == "mp3" else ["-c:a", "pcm_s16le", "-f", "wav"]
    return subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0", *tempo, *codec, "pipe:1"],
                          input=audio.tobytes(), capture_output=True, check=True).stdout


def create_app(engine: Engine | None = None, token: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine or Engine()
        yield

    app = FastAPI(title="Yerel Türkçe TTS", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def allowed(authorization: Annotated[str | None, Header()] = None) -> None:
        if token and not secrets.compare_digest((authorization or "").encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "Geçersiz veya eksik token")

    @app.exception_handler(HTTPException)
    async def openai_style(_: Request, e: HTTPException) -> JSONResponse:
        return JSONResponse({"error": {"message": e.detail, "type": "invalid_request_error" if e.status_code < 500 else "server_error"}}, e.status_code)

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "model": MODEL}

    @app.post("/v1/audio/speech", dependencies=[Depends(allowed)])
    def speech(body: SpeechRequest) -> Response:
        if body.voice not in VOICES:
            raise HTTPException(400, f"Bilinmeyen ses: {body.voice[:40]}. Seçenekler: {', '.join(VOICES)}")
        if not any(c.isalnum() for c in body.input):
            raise HTTPException(400, "Metinde okunacak bir şey yok")
        start = time.perf_counter()
        try:
            audio, info = app.state.engine.speak(body.input, VOICES[body.voice])
            data = encode(audio, body.speed, body.response_format)
        except Exception as e:  # ayrıntı yalnız günlüğe: istemci yedek yola geçebilsin
            print(json.dumps({"olay": "hata", "tur": type(e).__name__, "karakter": len(body.input)}, ensure_ascii=False), flush=True)
            raise HTTPException(500, "Ses üretilemedi") from e
        info = {"olay": "ses", "ses": body.voice, "karakter": len(body.input), "ses_sn": round(len(audio) / RATE / body.speed, 2), "hiz": body.speed,
                "ton_istendi": bool(body.instructions), **info, "toplam_sn": round(time.perf_counter() - start, 2)}
        print(json.dumps(info, ensure_ascii=False), flush=True)
        return Response(data, media_type=MEDIA[body.response_format],
                        headers={"X-Audio-Seconds": str(info["ses_sn"]), "X-Attempts": str(info["deneme"]), "X-Silence-Seconds": str(info["kalan_sessizlik_sn"])})

    return app


def main() -> int:
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    load_dotenv(ROOT / ".env")
    token = os.getenv("TTS_TOKEN", "").strip()
    if not token and args.host not in LOCAL:
        print("❌ .env içinde TTS_TOKEN yok. Servis token olmadan yalnız bu bilgisayardan çağrılabilir (--host 127.0.0.1).")
        return 1
    print(f"Ses servisi: http://{args.host}:{args.port}/v1/audio/speech · token {'açık' if token else 'kapalı (yalnız bu bilgisayar)'}", flush=True)
    uvicorn.run(create_app(token=token or None), host=args.host, port=args.port, access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
