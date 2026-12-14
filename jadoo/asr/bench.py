"""Score speech-to-text candidates on the private test set recorded with `jadoo asr record`.

    .venv/bin/python asr/bench.py [--out results.json]

Reads ~/.jadoo/asr/corpus/index.jsonl (reference text, Apple's live transcript, WAV) and runs each
local model on every WAV. Reports word error rate (WER), character error rate (CER), key-term
accuracy (names/vocabulary the owner relies on) per category, and warm latency per phrase.
Key terms come from ~/.jadoo/asr/terms.json (private), so no names live in this repo."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path

import jiwer

DIR = Path.home() / ".jadoo" / "asr"
INDEX = DIR / "corpus" / "index.jsonl"
TERMS = DIR / "terms.json"
SAME = {"maximize": "maximise", "stomachache": "stomach ache", "okay": "ok", "prepod": "pre prod",
        "preprod": "pre prod", "pull request": "pull request"}


def norm(s: str) -> str:
    s = s.lower().replace("-", " ").replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]", " ", s)
    s = " ".join(s.split())
    for a, b in SAME.items():
        s = re.sub(rf"\b{a}\b", b, s)
    return s


def squash(s: str) -> str:
    return norm(s).replace(" ", "")


def load16(path: str):
    import soundfile as sf
    import torch
    import torchaudio
    a, sr = sf.read(path, dtype="float32")
    a = a.mean(1) if a.ndim > 1 else a
    return torchaudio.functional.resample(torch.from_numpy(a), sr, 16000).numpy()


def run_parakeet(rows, repo="mlx-community/parakeet-tdt-0.6b-v2"):
    import mlx.core as mx
    from parakeet_mlx import from_pretrained
    from parakeet_mlx.audio import get_logmel
    m = from_pretrained(repo)
    m.generate(get_logmel(mx.array(load16(rows[0]["wav"])), m.preprocessor_config))  # warm-up
    out = []
    for r in rows:
        a = load16(r["wav"])
        t = time.time()
        text = m.generate(get_logmel(mx.array(a), m.preprocessor_config))[0].text
        out.append((text.strip(), time.time() - t))
    return out


def run_whisper(rows, prompt: str | None = None, repo="mlx-community/whisper-large-v3-turbo"):
    import mlx_whisper
    mlx_whisper.transcribe(load16(rows[0]["wav"]), path_or_hf_repo=repo, language="en")  # warm-up
    out = []
    for r in rows:
        a = load16(r["wav"])
        t = time.time()
        text = mlx_whisper.transcribe(a, path_or_hf_repo=repo, language="en", initial_prompt=prompt,
                                      condition_on_previous_text=False)["text"]
        out.append((text.strip(), time.time() - t))
    return out


def run_apple_st(rows, binary: Path):
    """macOS 26 SpeechAnalyzer via asr/apple_asr.swift (build/apple_asr)."""
    res = subprocess.run([str(binary), "st", "en-IN", *[r["wav"] for r in rows]], capture_output=True, text=True, timeout=900)
    got = {}
    for line in res.stdout.splitlines():
        try:
            d = json.loads(line)
            got[d["file"]] = (d.get("text", ""), d.get("seconds", 0.0))
        except ValueError:
            pass
    return [got.get(r["wav"], ("", 0.0)) for r in rows]


def score(rows, hyps, terms):
    by_cat: dict[str, dict] = {}
    all_ref, all_hyp, term_hit, term_n, lat = [], [], 0, 0, []
    per = []
    for r, (h, secs) in zip(rows, hyps):
        ref, hyp = norm(r["ref"]), norm(h)
        all_ref.append(ref); all_hyp.append(hyp or "_")
        c = by_cat.setdefault(r["cat"], {"ref": [], "hyp": []})
        c["ref"].append(ref); c["hyp"].append(hyp or "_")
        mine = [t for t in terms if squash(t) in squash(r["ref"])]
        hit = [t for t in mine if squash(t) in squash(h)]
        term_hit += len(hit); term_n += len(mine)
        lat.append(secs)
        per.append({"id": r["id"], "ref": r["ref"], "hyp": h, "wer": round(jiwer.wer(ref, hyp or "_"), 3),
                    "missed_terms": [t for t in mine if t not in hit]})
    return {"wer": round(jiwer.wer(all_ref, all_hyp), 3), "cer": round(jiwer.cer(all_ref, all_hyp), 3),
            "terms": f"{term_hit}/{term_n}", "term_acc": round(term_hit / term_n, 3) if term_n else None,
            "by_cat": {k: round(jiwer.wer(v["ref"], v["hyp"]), 3) for k, v in by_cat.items()},
            "latency_p50": round(sorted(lat)[len(lat) // 2], 3) if lat else None,
            "latency_max": round(max(lat), 3) if lat else None, "per": per}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DIR / "results.json"))
    ap.add_argument("--models", default="apple_live,apple_st,parakeet,whisper,whisper_prompt")
    args = ap.parse_args()
    rows = [json.loads(l) for l in INDEX.read_text().splitlines() if l.strip()]
    terms = json.loads(TERMS.read_text())["terms"] if TERMS.exists() else []
    prompt = json.loads(TERMS.read_text()).get("prompt") if TERMS.exists() else None
    runners = {
        "apple_live": lambda: [(r["apple_sf"], 0.0) for r in rows],  # what Jadoo heard live (current)
        "apple_st": lambda: run_apple_st(rows, Path(__file__).resolve().parents[1] / "build" / "apple_asr"),
        "parakeet": lambda: run_parakeet(rows),
        "whisper": lambda: run_whisper(rows),
        "whisper_prompt": lambda: run_whisper(rows, prompt),
    }
    results = {}
    for name in args.models.split(","):
        t = time.time()
        try:
            results[name] = score(rows, runners[name](), terms)
        except Exception as e:  # one broken candidate must not hide the others
            results[name] = {"error": str(e)[:300]}
        r = results[name]
        print(f"{name:15} WER {r.get('wer')}  CER {r.get('cer')}  terms {r.get('terms')}  "
              f"p50 {r.get('latency_p50')}s  by_cat {r.get('by_cat')}  ({time.time() - t:.0f}s){'  ' + r['error'] if 'error' in r else ''}", flush=True)
    Path(args.out).write_text(json.dumps({"n": len(rows), "results": results}, indent=1))
    print("wrote", args.out)


if __name__ == "__main__":
    main()
