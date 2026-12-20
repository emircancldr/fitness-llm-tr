"""Duman testi: LM Studio'daki modele valid setinden birkaç örnek sorar (tam değerlendirme değil, o src/eval_run.py ile yapılır).

Her T2 araçlı örnek için iki tur:
  1. tur: araç çağrısına kadarki konuşma + araçlar (tool_choice auto) → hangi araç çağrıldı? (beklenenle yan yana)
  2. tur: veri setindeki araç sonuçlarıyla tam konuşma → son cevap geçerli JSON mu, intent ne?
T1 için: program JSON'u geçerli mi, gün sayısı iskeletle aynı mı?

Kullanım (LM Studio sunucusu açık, model yüklü):
  uv run python train/smoke_test.py --model <LM Studio model anahtarı> [--n 3] [--t1 1]
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent


def api_msgs(msgs):
    """Veri setinde arguments nesne (Gemma şablonu için); OpenAI API'si JSON metni bekliyor."""
    out = []
    for m in msgs:
        m = dict(m)
        if m.get("tool_calls"):
            m["tool_calls"] = [{**tc, "function": {**tc["function"],
                                                   "arguments": json.dumps(tc["function"]["arguments"], ensure_ascii=False)}}
                               for tc in m["tool_calls"]]
        out.append(m)
    return out


def ask(cli, model, msgs, tools=None, tool_choice=None, max_tokens=1500):
    kw = dict(model=model, messages=api_msgs(msgs), temperature=0, max_tokens=max_tokens)
    if tools:
        kw.update(tools=tools, tool_choice=tool_choice)
    t = time.time()
    r = cli.chat.completions.create(**kw)
    return r.choices[0].message, time.time() - t, r.usage


def parse(txt):
    txt = (txt or "").strip()
    if txt.startswith("```"):
        txt = txt.strip("`").removeprefix("json").strip()
    try:
        return json.loads(txt)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--n", type=int, default=3, help="T2 araçlı örnek sayısı")
    ap.add_argument("--t1", type=int, default=1, help="T1 program örneği sayısı")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # tee ile çalışırken satırlar anında görünsün
    cli = OpenAI(base_url="http://localhost:1234/v1", api_key="lm-studio")
    rows = [json.loads(l) for l in (ROOT / "data/final/valid.jsonl").open(encoding="utf-8")]
    rng = random.Random(a.seed)
    t2 = [r for r in rows if "tools" in r and any(m["role"] == "tool" for m in r["messages"])
          and not r["messages"][-1].get("tool_calls")]
    t1 = [r for r in rows if "tools" not in r]

    for i, r in enumerate(rng.sample(t2, a.n), 1):
        m = r["messages"]
        k = next(j for j, x in enumerate(m) if x.get("tool_calls"))
        exp = [(tc["function"]["name"], tc["function"]["arguments"]) for tc in m[k]["tool_calls"]]
        msg, dt, u = ask(cli, a.model, m[:k], r["tools"], "auto", 300)
        got = [(tc.function.name, json.loads(tc.function.arguments or "{}")) for tc in (msg.tool_calls or [])]
        print(f"\n=== T2 #{i} · kullanıcı: {m[k - 1]['content'][:120]!r}")
        print(f"  1. tur ({dt:.1f} sn, prompt {u.prompt_tokens} token)")
        print(f"     beklenen: {exp}\n     model   : {got or ('araç yok, metin: ' + repr((msg.content or '')[:150]))}")
        msg, dt, u = ask(cli, a.model, m[:-1], r["tools"], "none", 1200)
        js = parse(msg.content)
        exp_js = parse(m[-1]["content"]) or {}
        print(f"  2. tur ({dt:.1f} sn, {u.completion_tokens} token) · JSON {'✅' if js else '❌'} · "
              f"intent {js.get('intent') if js else '-'} (beklenen {exp_js.get('intent')})")
        print(f"     reply: {(js or {}).get('reply', msg.content or '')[:400]!r}")

    for i, r in enumerate(rng.sample(t1, a.t1), 1):
        m = r["messages"]
        msg, dt, u = ask(cli, a.model, m[:-1], max_tokens=3000)
        js, exp_js = parse(msg.content), parse(m[-1]["content"]) or {}
        days = len(js.get("days", [])) if js else None
        print(f"\n=== T1 #{i} ({dt:.1f} sn, prompt {u.prompt_tokens} / çıktı {u.completion_tokens} token) · "
              f"JSON {'✅' if js else '❌'} · gün {days} (beklenen {len(exp_js.get('days', []))})")
        print(f"     rationale: {(js or {}).get('rationale', msg.content or '')[:400]!r}")


if __name__ == "__main__":
    main()
