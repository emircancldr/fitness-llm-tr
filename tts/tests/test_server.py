"""Ses servisi: biçim, hata, token ve sessizlik denetimi. Gerçek model yüklenmez, yerine sahte bir ses üretici konur.

Çalıştırma: uv run --with pytest pytest tts/tests -q
"""
import io
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from quality import quiet_gaps  # noqa: E402
from tts_server import RATE, Engine, create_app, pieces  # noqa: E402


def tone(seconds: float) -> np.ndarray:
    return 0.3 * np.sin(2 * np.pi * 220 * np.arange(int(seconds * RATE)) / RATE).astype(np.float32)


class FakeTTS:
    """İlk `bad` denemede ortasında 3 sn susar."""
    def __init__(self, bad: int = 0, fail: bool = False):
        self.bad, self.fail, self.calls = bad, fail, []

    def say(self, text, voice, seed):
        self.calls.append((text, voice, seed))
        if self.fail:
            raise RuntimeError("gizli ayrıntı")
        return np.concatenate([tone(1), np.zeros(RATE * 3, np.float32), tone(1)]) if len(self.calls) <= self.bad else tone(2)


def client(tts, token=None):
    return TestClient(create_app(Engine(tts), token))


def test_mp3_wav_and_speed():
    with client(FakeTTS()) as c:
        r = c.post("/v1/audio/speech", json={"model": "x", "input": "3x12 yap", "voice": "yazgi-female-01", "instructions": "Neşeli", "response_format": "wav"})
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
        assert abs(sf.read(io.BytesIO(r.content))[0].shape[0] / RATE - 2) < 0.1
        r = c.post("/v1/audio/speech", json={"input": "Merhaba", "speed": 1.25})
        data, rate = sf.read(io.BytesIO(r.content))
        assert r.headers["content-type"] == "audio/mpeg" and abs(len(data) / rate - 1.6) < 0.15


def test_text_goes_through_normalizer():
    tts = FakeTTS()
    with client(tts) as c:
        c.post("/v1/audio/speech", json={"input": "4x8 Squat", "voice": "yazgi-male-04"})
    assert tts.calls == [("4 set 8 tekrar skuat", "male-04", 2026)]


@pytest.mark.parametrize("bad,attempts,silence", [(0, "1", "0"), (1, "2", "0"), (2, "3", "0"), (9, "3", "3.0")])
def test_silence_guard(bad, attempts, silence):
    with client(FakeTTS(bad)) as c:
        r = c.post("/v1/audio/speech", json={"input": "Merhaba"})
        assert r.status_code == 200 and r.headers["x-attempts"] == attempts and float(r.headers["x-silence-seconds"]) == float(silence)


@pytest.mark.parametrize("body,status", [({"input": "a", "voice": "alloy"}, 400), ({"input": ""}, 422), ({"input": "x" * 5000}, 422), ({"input": "?!"}, 400),
                                         ({"input": "a", "speed": 9}, 422), ({"input": "a", "response_format": "opus"}, 422)])
def test_bad_requests(body, status):
    with client(FakeTTS()) as c:
        assert c.post("/v1/audio/speech", json=body).status_code == status


def test_token():
    with client(FakeTTS(), token="dogru") as c:
        for header in ({}, {"Authorization": "Bearer yanlis"}, {"Authorization": "dogru"}):
            assert c.post("/v1/audio/speech", json={"input": "a"}, headers=header).status_code == 401
        assert c.post("/v1/audio/speech", json={"input": "a"}, headers={"Authorization": "Bearer dogru"}).status_code == 200
        assert c.get("/health").status_code == 200


def test_error_hides_details_and_text(capsys):
    with client(FakeTTS(fail=True)) as c:
        r = c.post("/v1/audio/speech", json={"input": "özel cümle"})
    assert r.status_code == 500 and "gizli" not in r.text and "özel" not in capsys.readouterr().out


def test_quiet_gaps_ignores_edges_and_short_pauses():
    z = lambda s: np.zeros(int(s * RATE), np.float32)  # noqa: E731
    assert quiet_gaps(np.concatenate([z(3), tone(1), z(1), tone(1), z(3)]), RATE) == []
    assert quiet_gaps(np.concatenate([tone(1), z(2.5), tone(1)]), RATE) == [(1.0, 2.5)]


def test_long_text_is_split_and_only_bad_piece_is_redone():
    text = "Bugün 2. sette dur ve dinlen. " * 40                  # 1.200 karakter
    parts = pieces(text)
    assert len(parts) == 3 and all(len(p) <= 450 and p.endswith("dinlen.") for p in parts) and " ".join(parts) == text.strip()
    assert pieces("Kısa metin. İkinci cümle!") == ["Kısa metin. İkinci cümle!"]
    tts = FakeTTS(bad=1)
    with client(tts) as c:
        r = c.post("/v1/audio/speech", json={"input": text})
    assert r.headers["x-attempts"] == "2" and len(tts.calls) == 4 and float(r.headers["x-silence-seconds"]) == 0
    assert abs(float(r.headers["x-audio-seconds"]) - (3 * 2 + 2 * 0.35)) < 0.05
