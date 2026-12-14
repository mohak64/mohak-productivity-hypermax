"""Second-pass speech recognition: re-transcribe each finished phrase with Whisper large-v3-turbo
(MLX, on-device) primed with the owner's vocabulary, and pick per phrase between it and Apple's live
text (asr_hybrid.choose: Whisper for English, Apple for Hinglish, never an invented wake word).

Measured on 40 of the owner's real recordings (asr/bench.py): word errors 17.5% -> 10.3%, key terms
13/36 -> 28/36, +0.39 s per phrase. Apple's live recogniser still detects the wake word and the end
of a phrase; this only replaces the text. Off with JADOO_ASR=apple."""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import threading
import time
from pathlib import Path

from asr_hybrid import choose, is_hinglish

REPO_ID = "mlx-community/whisper-large-v3-turbo"
DIR = Path.home() / ".jadoo" / "asr"
LIVE_LOG = DIR / "live.jsonl"   # local only: apple vs whisper vs chosen, for addressed phrases
TIMEOUT = 1.5                   # longer than this: use Apple's text (never make the owner wait)


class SecondPass:
    def __init__(self, log):
        self.log = log
        self.ready = threading.Event()
        self.enabled = os.environ.get("JADOO_ASR", "hybrid") != "apple"
        self.pool = cf.ThreadPoolExecutor(max_workers=1)  # MLX: one transcription at a time
        self.busy = threading.Event()  # a slow job still running: don't queue the next phrase behind it
        if self.enabled:
            self.pool.submit(self._warm)

    def _warm(self) -> None:
        try:
            import mlx_whisper
            import numpy as np
            rng = np.random.default_rng(0)
            for secs in (2, 5, 9):  # real phrase lengths: the first real phrase was >1.5 s after a 1 s warm-up
                noise = (rng.standard_normal(16000 * secs) * 0.003).astype(np.float32)
                mlx_whisper.transcribe(noise, path_or_hf_repo=REPO_ID, language="en", condition_on_previous_text=False)
            self.ready.set()
            self.log("second-pass ASR ready (whisper large-v3-turbo)")
        except Exception as e:
            self.log(f"second-pass ASR unavailable, using Apple only: {e}")

    def prompt(self) -> str:
        """The owner's vocabulary: private terms + contact first names + app names (≤ ~80 words)."""
        parts = []
        try:
            parts.append(json.loads((DIR / "terms.json").read_text()).get("prompt", ""))
        except (OSError, ValueError):
            pass
        try:
            import contacts
            names = {c["name"].split()[0] for c in contacts.load()["contacts"] if not c["name"].startswith(("#", "@", "Me"))}
            parts.append(", ".join(sorted(names)) + ".")
        except Exception:
            pass
        parts.append("Slack, Chrome, Cursor, Paradev, Beekeeper, Grafana, Claude.")
        return " ".join(p for p in parts if p)[:600]

    def _transcribe(self, wav: str) -> str:
        self.busy.set()
        try:
            return self._run(wav)
        finally:
            self.busy.clear()

    def _run(self, wav: str) -> str:
        import mlx_whisper
        import soundfile as sf
        import torch
        import torchaudio
        a, sr = sf.read(wav, dtype="float32")
        a = a.mean(1) if a.ndim > 1 else a
        a16 = torchaudio.functional.resample(torch.from_numpy(a), sr, 16000).numpy()
        return mlx_whisper.transcribe(a16, path_or_hf_repo=REPO_ID, language="en", initial_prompt=self.prompt(),
                                      condition_on_previous_text=False)["text"].strip()

    def refine(self, apple_text: str, wav: str | None, record: bool = True) -> str:
        """The better text for this phrase, or Apple's when Whisper is off, not ready, slow or fails."""
        if not (self.enabled and self.ready.is_set() and wav and Path(wav).exists()) or self.busy.is_set():
            return apple_text
        import re
        words = re.sub(r"\b(?:(?:hey|hi|ok|okay)[,\s]+)?(?:ja+\s?d(?:o+|u+|ue|ew)|judo)\b", " ", apple_text, flags=re.I).split()
        if len(words) < 2:
            # a bare "Jadoo" (it arms the next phrase) or one word: Whisper invents words on so little
            # audio ("Jadoo" became "Jadoo, Close, Like." on 14 Dec) and Apple is reliable here
            return apple_text
        if is_hinglish(apple_text, ""):
            # Whisper on Hindi audio grinds to the 1.5 s limit and loses anyway (14 Dec benchmark):
            # Apple already said it's Hinglish, so keep its text without the wait
            return apple_text
        t0 = time.time()
        try:
            whisper = self.pool.submit(self._transcribe, wav).result(timeout=TIMEOUT)
        except cf.TimeoutError:
            self.log(f"second-pass ASR slower than {TIMEOUT}s; used Apple's text")
            return apple_text
        except Exception as e:
            self.log(f"second-pass ASR failed ({e}); used Apple's text")
            return apple_text
        chosen = choose(apple_text, whisper)
        if record:
            try:
                DIR.mkdir(parents=True, exist_ok=True)
                with open(LIVE_LOG, "a") as f:
                    f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "apple": apple_text, "whisper": whisper,
                                        "chosen": chosen, "ms": int((time.time() - t0) * 1000)}) + "\n")
            except OSError:
                pass
        return chosen
