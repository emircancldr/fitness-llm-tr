"""EVREN (OpenAI uyumlu) çağrı katmanı: istemci, eşzamanlılık sınırı, yeniden deneme, JSON çıkarma, üretim şeması.

Yalnız SENTETİK veri gönderilir. Anahtar .env'den okunur (EVREN_API_KEY, EVREN_BASE_URL); bu dosya anahtarı
hiçbir yere yazmaz veya loglamaz.

E1/E1b bulguları (docs/experiments.md):
- json_schema destekleniyor ama `uniqueItems` desteklenmiyor → `production_schema()` bu anahtarları çıkarır.
- gemma'da reasoning_effort yok; deepseek/glm/qwen'de var.
- gemma bazen JSON'u ```json çitine sarar → `extract_json` temizler.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]

TEACHERS = ["gemma-4-31b", "deepseek-v4.1-flash", "glm-5.3"]
JUDGE = "qwen3.8-flash-next"
SUPPORTS_REASONING_EFFORT = {"deepseek-v4.1-flash", "glm-5.3", "qwen3.8-flash-next"}
UNSUPPORTED_SCHEMA_KEYS = {"uniqueItems"}

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>|<\|channel>.*?<channel\|>", re.S)
THINK_TAG_RE = re.compile(r"</?think>|<\|channel>|<channel\|>")
FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def strip_keys(schema, keys: set[str]):
    if isinstance(schema, dict):
        return {k: strip_keys(v, keys) for k, v in schema.items() if k not in keys}
    if isinstance(schema, list):
        return [strip_keys(v, keys) for v in schema]
    return schema


def load_schema(name: str) -> dict:
    return json.loads((ROOT / "spec" / name).read_text(encoding="utf-8"))


def production_schema(name: str) -> dict:
    """EVREN dilbilgisi motorunun tanıdığı alt şema (tam şema validate.py'de kalır)."""
    schema = strip_keys(load_schema(name), UNSUPPORTED_SCHEMA_KEYS)
    schema.pop("$schema", None)
    schema.pop("$id", None)
    return schema


def response_format_for(schema_file: str, name: str) -> dict:
    return {"type": "json_schema", "json_schema": {"name": name, "schema": production_schema(schema_file), "strict": False}}


def extract_json(text: str | None):
    """Model metninden ilk geçerli JSON nesnesini çıkarır (düşünme blokları ve kod çitleri temizlenir).
    Dönüş: (obj | None, hata_metni | None)."""
    if not text or not text.strip():
        return None, "boş içerik"
    t = THINK_BLOCK_RE.sub("", text)
    t = THINK_TAG_RE.sub("", t).strip()
    m = FENCE_RE.search(t)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t), None
    except json.JSONDecodeError:
        pass
    start = t.find("{")
    while start != -1:   # dengeli parantezle ilk nesneyi bul
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if in_str:
                esc = (ch == "\\" and not esc)
                if ch == '"' and not esc:
                    in_str = False
                elif ch != "\\":
                    esc = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(t[start:i + 1]), None
                    except json.JSONDecodeError:
                        break
        start = t.find("{", start + 1)
    return None, "JSON parse edilemedi"


def make_client():
    from openai import AsyncOpenAI
    load_dotenv(ROOT / ".env")
    key = os.getenv("EVREN_API_KEY")
    if not key:
        raise SystemExit("EVREN_API_KEY .env içinde bulunamadı (fitness-llm-tr/.env).")
    return AsyncOpenAI(api_key=key, base_url=os.getenv("EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1"),
                       timeout=900, max_retries=0)


class Caller:
    """Eşzamanlı çağrı sınırı + 429/5xx için üstel bekleme. Her çağrının ham sonucunu sözlük olarak döndürür."""

    def __init__(self, client, concurrency: int = 8, retries: int = 8, reasoning_effort: str | None = "low"):
        self.client = client
        self.sem = asyncio.Semaphore(concurrency)
        self.retries = retries
        self.reasoning_effort = reasoning_effort
        self.last_ratelimit: dict = {}

    async def chat(self, model: str, messages: list[dict], **kw) -> dict:
        from openai import APIConnectionError, APIStatusError, APITimeoutError
        params = {"model": model, "messages": messages, **{k: v for k, v in kw.items() if not k.startswith("_")}}
        if self.reasoning_effort and model in SUPPORTS_REASONING_EFFORT and "reasoning_effort" not in params:
            params["reasoning_effort"] = self.reasoning_effort
        attempt = 0
        while True:
            attempt += 1
            t0 = time.time()
            try:
                async with self.sem:
                    raw = await self.client.chat.completions.with_raw_response.create(**params)
                resp = raw.parse()
                self.last_ratelimit = {k: v for k, v in raw.headers.items() if k.lower().startswith("x-ratelimit")}
                return self._pack(resp, time.time() - t0, attempt)
            except APIStatusError as e:
                retriable = e.status_code in (429, 500, 502, 503, 504)
                if not retriable or attempt > self.retries:
                    return {"ok": False, "status": e.status_code, "error": str(e)[:600],
                            "latency_s": round(time.time() - t0, 2), "attempts": attempt}
            except (APIConnectionError, APITimeoutError) as e:
                if attempt > self.retries:
                    return {"ok": False, "status": None, "error": f"{type(e).__name__}: {e}"[:600],
                            "latency_s": round(time.time() - t0, 2), "attempts": attempt}
            await asyncio.sleep(min(120, 5 * 2 ** (attempt - 1)))   # 5, 10, 20, 40, 80, 120... sn

    @staticmethod
    def _pack(resp, latency: float, attempts: int) -> dict:
        choice = resp.choices[0]
        msg = choice.message
        extra = getattr(msg, "model_extra", None) or {}
        tool_calls = [{"id": tc.id, "type": "function",
                       "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}
                      for tc in (msg.tool_calls or [])]
        usage = resp.usage.model_dump() if resp.usage else {}
        details = usage.get("completion_tokens_details") or {}
        return {"ok": True, "latency_s": round(latency, 2), "attempts": attempts,
                "finish_reason": choice.finish_reason, "content": msg.content, "tool_calls": tool_calls,
                "reasoning": extra.get("reasoning_content") or extra.get("reasoning"),
                "usage": {"prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
                          "reasoning_tokens": details.get("reasoning_tokens")}}
