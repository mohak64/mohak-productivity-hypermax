"""Voice lock: only the enrolled owner's voice can command Jadoo.

Uses SpeechBrain's ECAPA-TDNN speaker model (spkrec-ecapa-voxceleb), running locally on CPU.
Audio never leaves the Mac. Each utterance -> 192-number voice embedding -> cosine similarity
with the owner's voiceprint (mean of the enrollment embeddings).

Files in ~/.jadoo/voice/: samples/*.wav (enrollment audio), voiceprint.npy, voice.json
(threshold + calibration stats). Delete the folder to re-enroll from scratch.

This is a convenience lock against people talking nearby, not high security: a recording of
the owner's voice would pass.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio

DIR = Path.home() / ".jadoo" / "voice"
MODEL_DIR = Path.home() / ".jadoo" / "models" / "spkrec-ecapa-voxceleb"
SAMPLE_RATE = 16000
DEFAULT_THRESHOLD = 0.40
MIN_SPEECH_SECONDS = 0.6


def _load_16k_mono(path: str) -> torch.Tensor:
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    wav = torch.from_numpy(data.T).mean(dim=0, keepdim=True)
    if sr != SAMPLE_RATE:
        wav = torchaudio.functional.resample(wav, sr, SAMPLE_RATE)
    return wav


def _trim_silence(wav: torch.Tensor) -> torch.Tensor:
    """Keep only the voiced part: utterance audio includes silence before and after speaking."""
    frame = SAMPLE_RATE // 50  # 20 ms
    x = wav[0]
    n = x.numel() // frame
    if n == 0:
        return wav
    energy = x[: n * frame].reshape(n, frame).pow(2).mean(dim=1).sqrt()
    floor = energy.quantile(0.1)
    voiced = energy > max(float(floor) * 3, 0.01)
    if not voiced.any():
        return wav[:, :0]
    idx = voiced.nonzero().flatten()
    start, end = max(int(idx[0]) - 5, 0), min(int(idx[-1]) + 5, n)
    return wav[:, start * frame: end * frame]


class VoiceLock:
    def __init__(self):
        from speechbrain.inference.speaker import EncoderClassifier

        self.model = EncoderClassifier.from_hparams(
            source="speechbrain/spkrec-ecapa-voxceleb", savedir=str(MODEL_DIR),
            run_opts={"device": "cpu"})
        self.cfg = json.loads((DIR / "voice.json").read_text()) if (DIR / "voice.json").exists() else {}
        self.print = np.load(DIR / "voiceprint.npy") if (DIR / "voiceprint.npy").exists() else None

    def embed(self, path: str) -> np.ndarray | None:
        wav = _trim_silence(_load_16k_mono(path))
        if wav.shape[1] < SAMPLE_RATE * MIN_SPEECH_SECONDS:
            return None
        with torch.no_grad():
            e = self.model.encode_batch(wav).squeeze().numpy()
        return e / np.linalg.norm(e)

    def enrolled(self) -> bool:
        return self.print is not None

    def verify(self, path: str) -> tuple[bool, float | None]:
        e = self.embed(path)
        if e is None or self.print is None:
            return False, None
        score = float(np.dot(e, self.print))
        return score >= self.cfg.get("threshold", DEFAULT_THRESHOLD), round(score, 3)

    # ------------------------------------------------------------ enrollment

    def add_sample(self, path: str) -> bool:
        """Keep a copy of one enrollment utterance if it has enough speech."""
        if self.embed(path) is None:
            return False
        (DIR / "samples").mkdir(parents=True, exist_ok=True)
        shutil.copy(path, DIR / "samples" / f"{int(time.time() * 1000)}.wav")
        return True

    def sample_count(self) -> int:
        return len(list((DIR / "samples").glob("*.wav"))) if (DIR / "samples").exists() else 0

    def finalize(self) -> dict:
        """Build the voiceprint from all samples and pick a threshold from leave-one-out scores."""
        embs = [e for e in (self.embed(str(p)) for p in sorted((DIR / "samples").glob("*.wav"))) if e is not None]
        if len(embs) < 3:
            raise ValueError("need at least 3 usable samples")
        E = np.stack(embs)
        # Drop outliers (a stray sound or another voice caught at the start), as long as at least
        # 5 samples stay: a sample that matches the rest at < 0.4 isn't the same speaker.
        def loo_scores(M):
            out = []
            for i in range(len(M)):
                rest = np.delete(M, i, axis=0).mean(axis=0)
                out.append(float(np.dot(M[i], rest / np.linalg.norm(rest))))
            return out
        while len(E) > 5:
            s = loo_scores(E)
            worst = int(np.argmin(s))
            if s[worst] >= 0.4:
                break
            E = np.delete(E, worst, axis=0)
        loo = []
        for i in range(len(E)):
            rest = np.delete(E, i, axis=0).mean(axis=0)
            loo.append(float(np.dot(E[i], rest / np.linalg.norm(rest))))
        centroid = E.mean(axis=0)
        centroid /= np.linalg.norm(centroid)
        # Owner's own phrases score around min(loo) at worst; other people typically score < 0.3.
        threshold = round(max(0.30, min(DEFAULT_THRESHOLD + 0.1, min(loo) - 0.08)), 3)
        np.save(DIR / "voiceprint.npy", centroid)
        self.cfg = {"threshold": threshold, "samples": len(E), "loo_min": round(min(loo), 3),
                    "loo_mean": round(float(np.mean(loo)), 3), "created": time.strftime("%Y-%m-%d %H:%M")}
        (DIR / "voice.json").write_text(json.dumps(self.cfg, indent=2))
        self.print = centroid
        return self.cfg

    @staticmethod
    def reset() -> None:
        shutil.rmtree(DIR, ignore_errors=True)
