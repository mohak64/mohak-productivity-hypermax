"""Quick look: Whisper large-v3-turbo vs Parakeet TDT v2 on a few local WAVs (no ground truth)."""
import glob, sys, time
import mlx.core as mx, mlx_whisper, soundfile as sf, torch, torchaudio
from parakeet_mlx import from_pretrained
from parakeet_mlx.audio import get_logmel

def load16(f):
    a, sr = sf.read(f, dtype="float32")
    a = a.mean(1) if a.ndim > 1 else a
    return torchaudio.functional.resample(torch.from_numpy(a), sr, 16000).numpy()

pk = from_pretrained("mlx-community/parakeet-tdt-0.6b-v2")
files = sys.argv[1:] or sorted(glob.glob("/Users/apple/.jadoo/voice/samples/*.wav"))[:4]
for f in files:
    a = load16(f)
    t = time.time(); w = mlx_whisper.transcribe(a, path_or_hf_repo="mlx-community/whisper-large-v3-turbo", language="en")["text"].strip(); tw = time.time() - t
    t = time.time(); p = pk.generate(get_logmel(mx.array(a), pk.preprocessor_config))[0].text.strip(); tp = time.time() - t
    print(f"{len(a)/16000:4.1f}s audio\n  whisper  {tw:.2f}s: {w}\n  parakeet {tp:.2f}s: {p}", flush=True)
