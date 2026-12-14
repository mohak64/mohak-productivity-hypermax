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
DEFAULT_THRESHOLD = 0.34
MIN_SPEECH_SECONDS = 0.4


def _load_16k_mono(path: str) -> torch.Tensor:
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    wav = torch.from_numpy(data.T).mean(dim=0, keepdim=True)
    if sr != SAMPLE_RATE:
        wav = torchaudio.functional.resample(wav, sr, SAMPLE_RATE)
    return wav


def _trim_silence(wav: torch.Tensor) -> torch.Tensor:
    """Keep only voiced audio: drop silence at the ends AND pauses/breaths inside the phrase.
    A one-second command is mostly gaps; scoring the gaps made short commands from the owner look
    like a stranger (measured: a 5th percentile of 0.05 on 0.8 s clips before this)."""
    frame = SAMPLE_RATE // 50  # 20 ms
    x = wav[0]
    n = x.numel() // frame
    if n == 0:
        return wav
    frames = x[: n * frame].reshape(n, frame)
    energy = frames.pow(2).mean(dim=1).sqrt()
    floor = float(energy.quantile(0.1))
    voiced = energy > max(floor * 3, 0.01)
    # keep a little context around voiced frames so words aren't clipped
    keep = voiced.clone()
    for shift in (1, 2, 3):
        keep[:-shift] |= voiced[shift:]
        keep[shift:] |= voiced[:-shift]
    if not keep.any():
        return wav[:, :0]
    return frames[keep].reshape(1, -1)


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
        pairs = [(p, self.embed(str(p))) for p in sorted((DIR / "samples").glob("*.wav"))]
        pairs = [(p, e) for p, e in pairs if e is not None]
        kept = [p for p, _ in pairs]
        embs = [e for _, e in pairs]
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
            kept.pop(worst)
        loo = []
        for i in range(len(E)):
            rest = np.delete(E, i, axis=0).mean(axis=0)
            loo.append(float(np.dot(E[i], rest / np.linalg.norm(rest))))
        centroid = E.mean(axis=0)
        centroid /= np.linalg.norm(centroid)
        # Owner's own phrases score around min(loo) at worst; other people typically score < 0.3.
        # Calibrate on COMMAND-LENGTH clips, not whole sentences: commands are ~1 s of speech and
        # score lower. Threshold = the owner's 5th percentile on 0.8 s clips (each scored against a
        # voiceprint built without its own sample) minus a margin, kept within [0.28, 0.45].
        # Measured 2026-12-14: owner p5 0.44, three other voices never above 0.21.
        short = []
        for i, path in enumerate(kept):
            rest = np.delete(E, i, axis=0).mean(axis=0)
            rest /= np.linalg.norm(rest)
            w = _trim_silence(_load_16k_mono(str(path)))
            n = int(0.8 * SAMPLE_RATE)
            for j in range(0, w.shape[1] - n + 1, n):
                with torch.no_grad():
                    e = self.model.encode_batch(w[:, j:j + n]).squeeze().numpy()
                short.append(float(np.dot(e / np.linalg.norm(e), rest)))
        p5 = float(np.percentile(short, 5)) if short else DEFAULT_THRESHOLD + 0.1
        threshold = round(max(0.28, min(0.45, p5 - 0.1)), 3)
        np.save(DIR / "voiceprint.npy", centroid)
        self.cfg = {"threshold": threshold, "samples": len(E), "loo_min": round(min(loo), 3),
                    "loo_mean": round(float(np.mean(loo)), 3), "short_p5": round(p5, 3), "created": time.strftime("%Y-%m-%d %H:%M")}
        (DIR / "voice.json").write_text(json.dumps(self.cfg, indent=2))
        self.print = centroid
        return self.cfg

    # ------------------------------------------------------------ adaptation
    ADAPT_MIN = 0.5   # only clearly-owner phrases teach the voiceprint (another voice never gets in)
    ADAPT_MAX = 30    # most recent adapted phrases kept

    def adapt(self, path: str) -> None:
        """Fold a confidently matched real command into the voiceprint, so it learns how the
        owner sounds when giving commands (short, natural) and not only when reading enrollment
        sentences. Enrollment embeddings always stay in; adapted ones are capped and rolling."""
        e = self.embed(path)
        if e is None or self.print is None:
            return
        base_f, adapt_f = DIR / "enroll.npy", DIR / "adapted.npy"
        if not base_f.exists():
            base = [x for x in (self.embed(str(p)) for p in sorted((DIR / "samples").glob("*.wav"))) if x is not None]
            np.save(base_f, np.stack(base))
        base = np.load(base_f)
        adapted = np.load(adapt_f) if adapt_f.exists() else np.zeros((0, base.shape[1]))
        adapted = np.vstack([adapted, e[None, :]])[-self.ADAPT_MAX:]
        np.save(adapt_f, adapted)
        c = np.vstack([base, adapted]).mean(axis=0)
        self.print = c / np.linalg.norm(c)
        np.save(DIR / "voiceprint.npy", self.print)

    @staticmethod
    def reset() -> None:
        shutil.rmtree(DIR, ignore_errors=True)
