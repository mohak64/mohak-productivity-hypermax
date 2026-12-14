"""ASR test-set recording ("jadoo asr record"): the owner reads sentences with known text through
Jadoo's own listener, so each recording is real (same mic, room, accent) and also carries what
Apple's live recogniser heard — the baseline. Everything stays in ~/.jadoo/asr (private)."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

DIR = Path.home() / ".jadoo" / "asr"
SENTENCES = DIR / "sentences.json"   # private: {"sentences": [{"cat", "text"}, …]}
CORPUS = DIR / "corpus"
INDEX = CORPUS / "index.jsonl"       # one line per recording: id, cat, ref, apple_sf, wav, at


class Recorder:
    def __init__(self):
        self.items: list[dict] = []
        self.i = 0
        self.last = 0.0

    def start(self, redo_all: bool = False) -> dict:
        self.items = json.loads(SENTENCES.read_text())["sentences"]
        CORPUS.mkdir(parents=True, exist_ok=True)
        done = set() if redo_all else {r["id"] for r in rows()}
        self.i = next((n for n in range(len(self.items)) if f"s{n + 1:02d}" not in done), len(self.items))
        self.last = time.time()
        return self.status()

    def current(self) -> dict | None:
        return self.items[self.i] if self.i < len(self.items) else None

    def status(self) -> dict:
        cur = self.current()
        return {"n": self.i + 1, "total": len(self.items), "text": cur["text"] if cur else None,
                "recorded": len(rows())}

    def save(self, wav: str, apple_text: str) -> None:
        cur = self.current()
        rid = f"s{self.i + 1:02d}"
        dst = CORPUS / f"{rid}.wav"
        shutil.copy(wav, dst)
        keep = [r for r in rows() if r["id"] != rid]
        keep.append({"id": rid, "cat": cur["cat"], "ref": cur["text"], "apple_sf": apple_text,
                     "wav": str(dst), "at": time.strftime("%Y-%m-%d %H:%M:%S")})
        INDEX.write_text("".join(json.dumps(r) + "\n" for r in sorted(keep, key=lambda r: r["id"])))
        self.i += 1
        self.last = time.time()

    def back(self) -> None:
        self.i = max(0, self.i - 1)
        self.last = time.time()

    def skip(self) -> None:
        self.i += 1
        self.last = time.time()


def rows() -> list[dict]:
    try:
        return [json.loads(l) for l in INDEX.read_text().splitlines() if l.strip()]
    except OSError:
        return []
