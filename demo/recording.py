"""Jüri sigortası: canlı cevaplar ve sesler demo/kayit/ altına yazılır, canlı çağrı olmazsa oradan okunur.

Klasör .gitignore içindedir: kayıtlarda GPT çıktısı var, repoya girmez.
Her kayıt bir JSON dosyasıdır, sesin yanında aynı adlı .mp3 durur. Beğenilmeyen kayıt dosyası silinerek çıkarılır.
"""
import json
import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4

DIR = Path(__file__).resolve().parent / "kayit"


def words(message: str) -> str:
    """Büyük harf, noktalama ve boşluk farkı aynı soruyu kayıttan düşürmesin."""
    return " ".join(re.findall(r"\w+", message.replace("I", "ı").replace("İ", "i").lower()))


def save(key: list, context: dict | None, data: dict, audio: bytes | None) -> None:
    DIR.mkdir(exist_ok=True)
    now = datetime.now().astimezone()
    path = DIR / f"{key[0]}-{key[1]}-{now:%Y%m%d-%H%M%S}-{uuid4().hex[:6]}.json"
    if audio:
        path.with_suffix(".mp3").write_bytes(audio)
    row = {"recorded_at": now.isoformat(timespec="seconds"), "key": key, "context": context, "data": data}
    draft = path.with_suffix(".tmp")  # yarım kalan yazma bozuk kayıt bırakmasın
    draft.write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
    draft.rename(path)


def find(key: list, context: dict | None) -> tuple[dict, bytes | None] | None:
    """Aynı anahtarın kaydı. Birden çoksa sıra: konuşması ve programı birebir aynı olan, sesi de kayıtlı olan, en yeni."""
    rows = [(f, json.loads(f.read_text(encoding="utf-8"))) for f in DIR.glob("[!.]*.json")]
    spoken = [r["key"][2] for _, r in rows if r["key"][0] == "speech"]

    def voices(row: dict) -> int:
        answer = row["data"].get("json")
        text = (answer.get("reply") or answer.get("rationale")) if isinstance(answer, dict) else None
        return sum(s.startswith(text.strip()) for s in spoken) if isinstance(text, str) and text.strip() else 0

    same = [(f, r) for f, r in rows if r["key"] == key]
    if not same:
        return None
    file, row = max(same, key=lambda x: (x[1]["context"] == context, voices(x[1]), x[1]["recorded_at"]))
    audio = file.with_suffix(".mp3")
    return {**row["data"], "recorded_at": row["recorded_at"]}, audio.read_bytes() if audio.exists() else None
