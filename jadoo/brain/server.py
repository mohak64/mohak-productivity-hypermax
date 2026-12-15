"""Jadoo brain service: keeps Claude warm and runs actions. The listener app talks to it.

    python server.py            # normally started by launchd (see setup/install-jadoo.sh)

Listens on 127.0.0.1 only and requires the token in ~/.jadoo/token (created on first run,
readable only by this user), so other machines and other users cannot drive this Mac.

POST /utterance  {"text": "...", "source": "voice"|"text", "audio": "/path/to.wav"?}
    The listener sends: every utterance that contains the wake word, and, while in typing
    mode, every utterance. Returns {"ok", "mode", "handled", "results"|"error"}.
GET  /health
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import difflib
import shutil
import subprocess

from actions import LAST_SAID, front_process, in_call, restart_self, mac_context, press_keys, process_name, run_action, say, screen_snapshot, type_text
from agent import Agent
from guard import ENTER_KEYS, MESSAGING_APPS, RISKY_LABEL
from fastpath import fast_plan, split_app
import asr_corpus
from asr_second_pass import SecondPass
import drafting
import knowledge
import learned
from tasks import Tasks
import routines
from planner import Planner, PlannerError

HOME = Path.home() / ".jadoo"
TYPING_IDLE = 300       # a long prompt with pauses to think must never time out
ENROLL_IDLE = 60      # enrollment mode ends by itself after this long without a sample
ECHO_WINDOW = 10      # seconds after Jadoo speaks during which hearing the same words is its own echo
SEND_WORDS = {"send", "send it", "send that", "enter", "press enter", "hit enter", "submit", "go", "send now",
              "bhej do", "bhejo", "bhej de", "bhej", "send kar do", "send karo", "save", "save it", "save that"}
STOP_WORDS = {"stop", "stop typing", "cancel", "done typing", "exit typing", "stop it", "close", "close it", "exit",
              "stop listening", "go away", "done", "that's all", "thats all", "that's it", "thats it", "quit",
              "bas", "bas karo", "ruk", "ruk ja", "ruko", "band karo", "band kar do", "chup"}
POST_SEND_IDLE = 30   # after "send" in a prompt box, typing mode (and its banner) ends after this much silence


def asks_stop(text: str) -> bool:
    """A short phrase that only means "stop": "stop", "stop Jadoo", "Jadoo, close", "bas", or one misheard
    word + stop ("Charu stop"). Jadoo's name may be anywhere (14–16 Dec: "Stop Jadoo" and "Close" were typed)."""
    words = re.sub(r"[^a-z' ]", " ", WAKE.sub(" ", text.lower())).split()
    phrase = " ".join(words)
    return phrase in STOP_WORDS or (len(words) == 2 and words[1] == "stop")
CONFIRM_WORDS = {"confirm", "confirmed", "yes", "yes confirm", "yes do it", "do it", "go ahead", "yes go ahead",
                 "ok do it", "okay do it", "send it", "yes send it", "yes send", "approve", "proceed"}
CANCEL_WORDS = {"no", "cancel", "stop", "dont", "do not", "no thanks", "abort", "never mind", "nevermind"}
CONFIRM_WAIT = 45     # seconds to answer a confirmation question before it is cancelled
OWNER_TRUST = 60      # a too-short follow-up counts if the owner was clearly verified this recently
FRAGMENT_JOIN = 10    # a phrase that meant nothing is joined to the next one if it comes this soon
AMBIENT_MIN_WORDS = 3  # without "Jadoo", Claude only looks at sentences this long (fast commands: any)
FOLLOWUP = 20         # after a command works, keep listening this long without "Jadoo" (renewed by each one)
STATE_FILE = HOME / "state.json"  # mode survives a brain restart (e.g. mid-dictation)
MEMORY_SECONDS = 600  # short-term memory: what was said and done in the last 10 minutes
RECENT_FILE = HOME / "recent.json"


class Recent:
    """Rolling 10-minute memory shared by every tier (fast path, planner, agent), kept on disk so
    it survives brain restarts. Claude sees it with each command, so follow-ups like "now play
    it", "send that to Ritesh too", "move it back" work whichever tier did the earlier step."""

    def __init__(self):
        try:
            self.items = json.loads(RECENT_FILE.read_text())
        except (OSError, json.JSONDecodeError):
            self.items = []

    def add(self, said: str, did: str) -> None:
        self.items.append({"at": time.time(), "said": said[:200], "did": did[:300]})
        self._prune()
        RECENT_FILE.write_text(json.dumps(self.items))

    def _prune(self) -> None:
        cutoff = time.time() - MEMORY_SECONDS
        self.items = [i for i in self.items if i["at"] >= cutoff][-20:]

    def text(self) -> str:
        self._prune()
        if not self.items:
            return "(nothing in the last 10 minutes)"
        now = time.time()
        return "\n".join(f"- {int((now - i['at']) // 60)} min ago: said {i['said']!r} -> {i['did']}" for i in self.items)
PORT = int(os.environ.get("JADOO_PORT", "47823"))
LOG = HOME / "jadoo.log"

# Wake word as speech recognition tends to write it ("Jadoo", "Jadu", "Ja do", "Jaadu", "Judo"...),
# ANYWHERE in the utterance: whatever follows the last "Jadoo" is the command. When that isn't
# really a command (the owner talking about Jadoo), Claude returns nothing, so Jadoo stays silent.
WAKE = re.compile(r"\b(?:(?:hey|hi|ok|okay)[,\s]+)?(?:ja+\s?d(?:o+|u+|ue|ew)|judo)\b[,.!?\s]*", re.I)


def token() -> str:
    HOME.mkdir(mode=0o700, exist_ok=True)
    f = HOME / "token"
    if not f.exists():
        f.write_text(secrets.token_hex(24))
        f.chmod(0o600)
    return f.read_text().strip()


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a") as fh:
        fh.write(line + "\n")


def plan_risk(a: dict, front_app: str) -> str | None:
    """The guard's rules, applied to tier 0/1 actions (the agent has guard.py as a hook)."""
    app = a.get("app") or front_app
    if a["action"] == "menu_click":
        label = " > ".join(a.get("path", []))
        if label.lower().startswith("edit"):
            return None  # Edit menu = editing text (Edit > Delete removes the selection), never crucial
        if RISKY_LABEL.search(label) or re.search(r"\b(move to trash|empty trash)\b", label, re.I):
            return f"choose {label} in {app}"
    if a["action"] == "press_keys":
        keys = set(re.split(r"[+\s]+", a.get("keys", "").lower()))
        if {"cmd", "command"} & keys and ENTER_KEYS & keys:
            return f"press Command Enter in {app}"
        if {"cmd", "command"} & keys and {"delete", "backspace"} & keys:
            return f"press Command Delete in {app}"
        if ENTER_KEYS & keys and app in MESSAGING_APPS and "shift" not in keys:  # Shift+Enter = new line
            return f"press Enter in {app}, which sends"
    if a["action"] == "type_text" and a.get("press_enter") and app in MESSAGING_APPS:
        return f"type and send in {app}"
    return None


REFUSAL = re.compile(r"\b(can't|cannot|can not|couldn't|could not|unable|not able|isn't in|not in your|don't have|do not have|"
                     r"no way to|not sure (?:what|which|how))\b", re.I)


def refuses(actions: list[dict]) -> bool:
    """A plan that is only a spoken "I can't …" (Haiku gives up on things Jadoo can do)."""
    return bool(actions) and all(a.get("action") == "say" for a in actions) and \
        any(REFUSAL.search(a.get("text", "")) for a in actions)


def woke_stop(text: str) -> bool:
    woke, rest = strip_wake(text)
    return woke and re.sub(r"[^a-z ]", "", rest.lower()).strip() in ("stop", "stop it", "cancel", "abort", "enough")


def strip_wake(text: str) -> tuple[bool, str]:
    """(had_wake_word, text after the wake word)."""
    last = None
    for last in WAKE.finditer(text):
        pass
    if not last:
        return False, text.strip()
    return True, text[last.end():].strip(" ,.!?")


RESTART = re.compile(r"^\W*(?:(?:hey|hi|ok|okay)[,\s]+)?(?:(?:ja+\s?d(?:o+|u+|ue|ew)|judo)[,\s]+)?(?:please\s+)?"
                     r"(?:re-?start|reboot|reload)(?:\s+(?:yourself|(?:ja+\s?d(?:o+|u+|ue|ew)|judo)))?[\s.!?]*$", re.I)


def asks_restart(text: str) -> bool:
    """"Jadoo, restart" / "restart Jadoo" / "restart yourself": Jadoo's name (or "yourself") must be
    in it, so dictating the word "restart" never restarts anything."""
    return bool(RESTART.match(text)) and bool(WAKE.search(text) or re.search(r"\byourself\b", text, re.I))


def wake_leads(text: str) -> bool:
    """"Jadoo …" at the start. While dictating, a sentence that only MENTIONS Jadoo midway
    ("…right now I have to say Jadoo Paradev") is dictation, not a command."""
    m = WAKE.search(text)
    return bool(m) and not re.search(r"[a-z]", text[:m.start()], re.I)


class Brain:
    def __init__(self):
        self.planner = Planner()                     # Haiku: fast, for everyday commands
        self.planner_hard = Planner(job="planner_hard")  # Sonnet: only when Haiku refuses (starts on first use)
        self.mode = "command"          # or "typing"
        self.followup_until = 0.0
        self.island = "top"            # where the floating island sits: "top" (notch) or "bottom"
        self.quiet = False             # after "stop": hidden and deaf to ambient speech until "Jadoo …"
        self.always = True             # ambient: act on the owner's own voice without "Jadoo" (needs a voiceprint)
        self.fragment: dict | None = None   # last phrase that meant nothing (maybe half a sentence)
        self.status = {"state": "idle", "text": "", "at": 0.0}  # what the floating bar shows
        self.last_typing = 0.0         # typing mode ends by itself after TYPING_IDLE seconds
        self.typing_proc = ""          # the app typing mode types into (process name)
        self.last_typing_app = ""      # where the last prompt was dictated: "continue" goes back there
        self.typed_stack: list[str] = []  # chunks typed this session, newest last ("scratch that" removes one)
        self.typed_tail = ("", 0.0)    # last chunk typed and when: continues a sentence in lower case
        self.draft_only = False        # Slack draft: only send/clear/stop, never type conversation
        self.lock = threading.Lock()   # one utterance at a time
        self.recent = Recent()
        self.agent = Agent(on_finish=self._agent_done, log=log)
        self.tasks = Tasks()
        self.agent_task_id: int | None = None   # task the screen agent is working on
        self.agent_queue: list[tuple[int, str, dict]] = []  # (task id, task, context) waiting their turn
        self.confirm_since = 0.0
        self.pending: list[dict] | None = None   # tier 0/1 actions waiting for "confirm"
        self.voice = None              # VoiceLock, loaded in the background at startup (~5-15 s)
        self.voice_ready = threading.Event()
        self.owner_seen = 0.0
        self.enroll_target = 0
        self.asr = asr_corpus.Recorder()
        self.asr2 = SecondPass(log)       # Whisper re-transcribes finished phrases (Apple keeps wake/endpointing)  # "jadoo asr record": read the test sentences
        self.last_enroll = 0.0
        threading.Thread(target=self._load_voice, daemon=True).start()
        threading.Thread(target=self._routine_loop, daemon=True).start()
        self.restore_state()

    def _gold_cx(self) -> None:
        self._triage("gold cx", "Gold CX: check #gold-cx", "Draft reply for {id} (Cursor)")

    def _pagerduty(self) -> None:
        self._triage("pagerduty", "PagerDuty: check wealth alerts", "Investigate {id} (Cursor)", limit=3)

    def _triage(self, skill: str, label: str, session_label: str, limit: int = 10) -> None:
        """Background: list what needs the owner (headless Claude + the private skill, ~45 s), then
        one interactive Claude session in Cursor per item, each tracked as a task."""
        from actions import CX_REPO, CX_TOOLS, CX_STATE, PD_STATE, cursor_claude, cx_issues
        state = CX_STATE if skill == "gold cx" else PD_STATE
        tid = self.tasks.add(skill.replace(" ", "_"), label)
        try:
            env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
            from models import claude_bin, model
            subprocess.run([claude_bin(), "-p", "--model", model("triage"), "--output-format", "json",
                            "--allowedTools", CX_TOOLS + ",Write,Bash(mkdir:*)", "--", skill],
                           cwd=CX_REPO, capture_output=True, text=True, timeout=300, env=env)
            issues = cx_issues(state)
            todo = [i for i in issues if i.get("needs_reply", True) and i.get("status") != "drafted"][:limit]
            for i in todo:
                cursor_claude(f"{skill} {i['jira']}")
                self.tasks.add("cx_session", session_label.format(id=i["jira"]), jira=i["jira"])
                time.sleep(1)
            waiting = len(issues) - len(todo)
            noun = "alert" if skill == "pagerduty" else "issue"
            msg = (f"{len(todo)} {noun}{'s' if len(todo) != 1 else ''} need you, sessions opened in Cursor"
                   if todo else f"No {noun}s need you") + (f". {waiting} more don't" if waiting else "")
            self.recent.add(skill, msg + ": " + ", ".join(i["jira"] for i in todo))
            log(f"{skill}: {msg}: {[i['jira'] for i in todo]}")
            self.tasks.update(tid, "done", msg)
            say(msg)
        except Exception as e:
            log(f"{skill} failed: {e}")
            self.tasks.update(tid, "failed", str(e))
            say(f"{skill} failed")

    def _refocus(self) -> str:
        from actions import _activate, focus_prompt
        if self.typing_proc == process_name("Paradev"):
            return focus_prompt("Paradev")
        _activate(self.typing_proc)
        return f"{self.typing_proc} in front"

    def _ready_to_type(self) -> bool:
        """Before pasting: the keyboard must be in a text box of the typing app. If not, put it back
        (16 Dec 02:29: three phrases were 'typed' while nothing had focus and silently vanished)."""
        from actions import focused_field
        f = focused_field()
        if f.get("app") == self.typing_proc and f.get("role") in ("AXTextArea", "AXTextField", "AXComboBox"):
            return True
        log(f"typing: keyboard is in {f.get('app')!r}/{f.get('role')!r}, not a text box; refocusing")
        try:
            self._refocus()
        except Exception as e:
            log(f"typing: refocus failed: {e}")
        f = focused_field()
        return f.get("app") == self.typing_proc and f.get("role") in ("AXTextArea", "AXTextField", "AXComboBox")

    def _typing_expired(self) -> bool:
        """Typing ends by itself: TYPING_IDLE of silence while dictating, POST_SEND_IDLE after a send."""
        if self.mode != "typing":
            return False
        just_sent = getattr(self, "sent_at", 0) >= self.last_typing - 1
        return time.time() - self.last_typing > (POST_SEND_IDLE if just_sent else TYPING_IDLE)

    def _routine_loop(self) -> None:
        """Runs due routines as if the owner had said them; waits (up to 2 min) if Jadoo is busy."""
        while True:
            time.sleep(10)
            try:
                if self._typing_expired():  # the banner closes on its own, without waiting for speech
                    with self.lock:
                        if self._typing_expired():
                            self.mode = "command"
                            self.set_status("idle")
                            log("typing mode ended (idle)")
                from actions import cx_issues
                drafted = {i["jira"] for i in cx_issues() if i.get("status") == "drafted"}
                from actions import ACT_STATE
                act_saved = ACT_STATE.stat().st_mtime if ACT_STATE.exists() else 0
                for task in self.tasks.active("cx_session"):
                    if task.get("jira") in drafted:
                        self.tasks.update(task["id"], "done", "draft ready: say 'issue " + task["jira"][-3:] + "'")
                    elif not task.get("jira") and act_saved > task["started"]:
                        # an Activity session saved its drafts (14–16 Dec: these stayed "running" for days)
                        self.tasks.update(task["id"], "done", "drafts ready: say 'open the draft'")
                    elif time.time() - task["started"] > 45 * 60:
                        self.tasks.update(task["id"], "done", "still open in its Cursor terminal")
                for r in routines.due():
                    for _ in range(24):
                        if self.mode == "command":
                            break
                        time.sleep(5)
                    log(f"routine: {routines.describe(r)}")
                    self.handle("Jadoo " + r["command"], "text", None)
            except Exception as e:
                log(f"routine error: {e}")

    def _load_voice(self) -> None:
        try:
            from voice_lock import VoiceLock
            self.voice = VoiceLock()
            log(f"voice lock loaded; enrolled={self.voice.enrolled()} {self.voice.cfg}")
        except Exception as e:
            log(f"voice lock unavailable: {e}")
        finally:
            self.voice_ready.set()

    def voice_ok(self, source: str, audio: str | None, text: str = "") -> tuple[bool, float | None]:
        """Typed commands (CLI on this Mac) are trusted. Spoken ones must match the owner's
        voiceprint once one is enrolled; before enrollment every voice is accepted.
        A control word ("send", "stop", "confirm"…) is often too short to verify (score None);
        it is accepted only if the owner's voice was verified in the last OWNER_TRUST seconds."""
        if source != "voice":
            return True, None
        self.voice_ready.wait(timeout=30)
        if self.voice is None or not self.voice.enrolled():
            return True, None
        if not audio or not Path(audio).exists():
            return False, None
        ok, score = self.voice.verify(audio)
        if ok:
            self.owner_seen = time.time()
            if score is not None and score >= self.voice.ADAPT_MIN:
                self.voice.adapt(audio)  # the WAV is deleted by the listener right after
        elif score is not None:  # keep the last 20 rejected phrases (local only) to tune the lock
            rejected = HOME / "voice" / "rejected"
            rejected.mkdir(parents=True, exist_ok=True)
            shutil.copy(audio, rejected / f"{int(time.time())}-{score:.2f}.wav")
            for old in sorted(rejected.glob("*.wav"))[:-20]:
                old.unlink()
        elif (score is not None and score >= 0.2 and time.time() - self.owner_seen < OWNER_TRUST
              and re.sub(r"[^a-z ]", "", strip_wake(text)[1].lower()).strip() in CONFIRM_WORDS | CANCEL_WORDS | SEND_WORDS):
            # "confirm"/"send" are under a second: the owner scores 0.24–0.32 on them (14 Dec), other
            # people stay far lower; trusted only right after the owner was clearly verified
            return True, score
        elif score is None and time.time() - self.owner_seen < OWNER_TRUST:
            # Too short to judge right after the owner was clearly verified: a follow-up such as
            # "send", "laptop", "Slack". A phrase that CAN be judged and doesn't match is still refused.
            return True, None
        return ok, score

    def _refined(self, text: str, audio: str | None, record: bool = True) -> str:
        """Second-pass text for a phrase. A leading "Jadoo" Apple heard is kept (the listener may have
        added it for a follow-up, which Whisper never hears); a mid-sentence one is not re-added."""
        better = self.asr2.refine(text, audio, record=record)
        if better != text:
            if wake_leads(text) and not WAKE.search(better):
                better = "Jadoo " + better
            log(f"asr: {text!r} -> {better!r}")
        return better

    def ambient_active(self) -> bool:
        """Ambient listening only with a voiceprint (otherwise anyone nearby could drive the Mac), and
        not after "stop" until the owner says "Jadoo" again."""
        return self.always and not getattr(self, "quiet", False) and self.voice is not None and self.voice.enrolled()

    def go_quiet(self, why: str) -> dict:
        """"stop" = go away: stop the agent, pause music, close the island, no follow-up window, and
        ignore speech without "Jadoo" until he says it again (16 Dec: after "stop" the island kept
        "Listening…" and ambient kept picking up everything)."""
        if self.agent.running or self.agent_queue:
            for tid, _, _ in self.agent_queue:
                self.tasks.update(tid, "cancelled", "stopped by voice")
            self.agent_queue.clear()
            self.agent.stop()
        try:
            run_action({"action": "media", "command": "pause"})
        except Exception:
            pass  # no music playing
        self.followup_until = 0.0
        self.quiet = True
        self.mode = "command"
        self.set_status("idle")
        log(f"quiet until 'Jadoo' ({why})")
        return {"ok": True, "mode": self.mode, "handled": True, "results": ["quiet"]}

    def _ambient_block(self, rest: str, audio: str | None) -> str | None:
        """Why a phrase without "Jadoo" must be ignored, or None if it may be for Jadoo. Strict:
        the owner's voice must be clearly verified (no short-phrase trust), and never during a call."""
        if not self.ambient_active():
            return "no voiceprint" if self.always else "ambient off"
        if not rest:
            return "empty"
        if not audio or not Path(audio).exists():
            return "no audio"
        ok, score = self.voice.verify(audio)  # not voice_ok: colleagues' voices are never saved
        if not ok or score is None:
            return "not the owner" if score is not None else "too short to verify"
        if in_call():
            return "in a call"
        self.owner_seen = time.time()
        return None

    def asr_record(self, action: str, ids: list[str] | None = None) -> dict:
        with self.lock:
            if action in ("start", "redo_all"):
                st = self.asr.start(redo_all=action == "redo_all", ids=ids)
                if st["text"]:
                    self.mode = "asr"
                    log(f"asr recording started at {st['n']}/{st['total']}")
                return dict(st, mode=self.mode)
            if action == "stop" and self.mode == "asr":
                self.mode = "command"
                log("asr recording stopped")
            return dict(self.asr.status() if self.asr.items else {}, mode=self.mode)

    def enroll(self, action: str, count: int = 10) -> dict:
        with self.lock:
            self.voice_ready.wait(timeout=60)
            if self.voice is None:
                return {"ok": False, "error": "voice model not available"}
            if action in ("start", "more"):
                if action == "start":
                    self.voice.reset()
                    self.voice.cfg, self.voice.print = {}, None
                    self.enroll_target = count
                else:  # add samples to the existing voiceprint (e.g. short commands said normally)
                    self.enroll_target = self.voice.sample_count() + count
                self.last_enroll = time.time()
                self.mode = "enrolling"
                log(f"enrollment started ({count} phrases)")
            elif action == "cancel":
                self.mode = "command"
            return {"ok": True, "mode": self.mode, "samples": self.voice.sample_count(),
                    "target": self.enroll_target, "enrolled": self.voice.enrolled(), "config": self.voice.cfg}

    def _drop_waiting_agent(self, why: str) -> None:
        """The screen agent's task is waiting for an OK that won't come: end it and start the next
        queued task. (14 Dec: one unanswered confirm blocked every later task for six hours.)"""
        tid = self.agent_task_id
        if tid is None or self.agent.running:
            return
        if self.tasks.get(tid) and self.tasks.get(tid)["state"] in ("needs_confirm", "running", "queued"):
            self.tasks.update(tid, "cancelled", why)
        log(f"task {tid} dropped ({why}); next in queue")
        self._next_agent()

    def start_agent(self, task: str, ctx: dict) -> int:
        """Run now if the screen agent is free, else queue (two agents clicking at once would fight)."""
        if self.agent_task_id is not None and not self.agent.running and self.mode != "confirming":
            self._drop_waiting_agent("its confirmation expired")  # watchdog: a stale wait never blocks the queue
        busy = self.agent.running or self.agent_task_id is not None
        tid = self.tasks.add("agent", task, state="queued" if busy else "running")
        if busy:
            self.agent_queue.append((tid, task, ctx))
            log(f"task {tid} queued behind task {self.agent_task_id}: {task!r}")
        else:
            self.agent_task_id = tid
            self.agent.start(task, ctx)
        return tid

    def _next_agent(self) -> None:
        self.agent_task_id = None
        while self.agent_queue:
            tid, task, ctx = self.agent_queue.pop(0)
            if self.tasks.get(tid) and self.tasks.get(tid)["state"] == "queued":
                self.agent_task_id = tid
                self.tasks.update(tid, "running")
                self.agent.start(task, dict(ctx, screen=screen_snapshot(), recent=self.recent.text()))
                return

    def _agent_done(self, outcome: dict) -> None:
        status = outcome.get("status")
        self.recent.add(self.agent.task, f"screen agent {status}: {outcome.get('text', '')}")
        tid = self.agent_task_id
        if tid is not None:
            self.tasks.update(tid, {"confirm": "needs_confirm", "done": "done", "answer": "done", "failed": "failed",
                                    "stopped": "cancelled"}.get(status, "failed"), outcome.get("text", ""))
        if status != "confirm":
            self._next_agent()
        if status == "confirm":
            self.mode = "confirming"
            self.confirm_since = time.time()
            detail = outcome.get("text", "This step is irreversible")
            short = re.split(r"\s*[(:;—-]\s|\. ", detail)[0].strip()  # "Press Enter in Slack (sends…)" -> "Press Enter in Slack"
            short = " ".join(short.split()[:12])
            say(f"Should I {short[0].lower() + short[1:]}? Say confirm" if short else "Confirm?")
            self.set_status("confirming", f"{outcome.get('text', '')}. Say confirm")
        else:
            self.mode = "command"
            if status == "answer":  # the task asked for information: say it
                say(outcome.get("text", "")[:300])
                self.set_status("reply", outcome.get("text", ""))
                self.followup_until = time.time() + FOLLOWUP
            if status == "done":
                subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"])
                self.followup_until = time.time() + FOLLOWUP  # "now show me the usage" needs no "Jadoo"
                self.set_status("done", outcome.get("text", ""))
            elif status == "failed":
                say("Couldn't do it. " + outcome.get("text", "")[:80])
                self.set_status("error", outcome.get("text", ""))

    def is_echo(self, text: str) -> bool:
        """True when the mic picked up Jadoo's own spoken reply."""
        said = LAST_SAID["text"].lower()
        if not said or time.time() - LAST_SAID["at"] > ECHO_WINDOW:
            return False
        heard = strip_wake(text)[1].lower().strip(" .!?")
        said = said.strip(" .!?")
        # An echo repeats (nearly) ALL of what Jadoo said; a short command that shares a few words
        # with it ("gold research" after "Saved, say gold research") is the owner speaking.
        if len(heard) < 0.6 * len(said):
            return False
        return said in heard or difflib.SequenceMatcher(None, said, heard).ratio() > 0.75

    def set_status(self, state: str, text: str = "") -> None:
        self.status = {"state": state, "text": text[:160], "at": time.time()}

    def save_state(self) -> None:
        STATE_FILE.write_text(json.dumps({"at": time.time(), "mode": self.mode, "always": self.always, "island": self.island,
                                          "typing_proc": self.typing_proc,
                                          "draft_only": self.draft_only, "last_typing": self.last_typing}))

    def restore_state(self) -> None:
        """After a restart, carry on typing/drafting if that was going on a moment ago."""
        try:
            s = json.loads(STATE_FILE.read_text())
        except (OSError, json.JSONDecodeError):
            return
        self.always = s.get("always", True)
        self.island = s.get("island", "top")
        if s.get("mode") == "typing" and time.time() - s.get("at", 0) < TYPING_IDLE:
            self.mode, self.typing_proc, self.draft_only = "typing", s.get("typing_proc", ""), s.get("draft_only", False)
            self.last_typing = time.time()
            log(f"restored typing mode into {self.typing_proc} after restart")

    def handle(self, text: str, source: str, audio: str | None) -> dict:
        try:
            return self._handle(text, source, audio)
        finally:
            self.save_state()

    def _handle(self, text: str, source: str, audio: str | None) -> dict:
        with self.lock:
            if source == "voice" and self.is_echo(text):
                heard_n = len(re.findall(r"\b(confirm|yes|cancel|no)\b", text.lower()))
                said_n = len(re.findall(r"\b(confirm|yes|cancel|no)\b", LAST_SAID["text"].lower()))
                if self.mode == "confirming" and heard_n > said_n:
                    last = re.findall(r"\b(confirm|yes|cancel|no)\b", text.lower())[-1]
                    text = f"Jadoo {last}"  # the owner answered over Jadoo's voice
                    log(f"answer heard over Jadoo's own voice: {last}")
                else:
                    log(f"ignored own voice: {text!r}")
                    return {"ok": True, "mode": self.mode, "handled": False}
            if self.mode == "asr":  # reading the test sentences: record, never act on them
                if time.time() - self.asr.last > 180:
                    self.mode = "command"
                    log("asr recording ended (idle)")
                elif source == "voice":
                    said = re.sub(r"[^a-z ]", "", text.lower()).strip()
                    if said in ("redo", "again", "redo that", "once more"):
                        self.asr.back()
                    elif said in ("skip", "skip it", "next"):
                        self.asr.skip()
                    elif said in ("stop recording", "stop", "pause recording"):
                        self.mode = "command"
                    elif audio and Path(audio).exists():
                        self.asr.save(audio, text)
                        log(f"asr: recorded {self.asr.pos}/{len(self.asr.queue)}")
                    if self.asr.current() is None:
                        self.mode = "command"
                        log("asr recording finished")
                        say("All sentences recorded. Thank you")
                    return {"ok": True, "mode": self.mode, "handled": True, "kept": True}
            if source in ("voice", "text") and asks_restart(text):
                ok, score = self.voice_ok(source, audio, text)
                if ok:
                    self.save_state()
                    say("Restarting")
                    log(f"restart asked by voice ({score})")
                    restart_self()
                    return {"ok": True, "mode": self.mode, "handled": True, "results": ["restarting"]}
            if self.mode == "command" and (asks_stop(text) or woke_stop(text)):
                return self.go_quiet(text.strip())
            if self.quiet and WAKE.search(text) and source == "voice":
                self.quiet = False  # he called Jadoo: listening again (ambient too)
                log("awake again")
            if self.mode == "agent":
                self.mode = "command"  # legacy state: the agent no longer blocks other commands
            if self.mode == "confirming":
                if time.time() - self.confirm_since > CONFIRM_WAIT:
                    self.mode = "command"
                    self.pending = None
                    log("confirmation timed out; cancelled")
                    self._drop_waiting_agent("no confirmation in time")
                else:
                    ok, score = self.voice_ok(source, audio, text)
                    if not ok:
                        log(f"ignored confirmation from another voice ({score})")
                        return {"ok": False, "mode": self.mode, "handled": False}
                    answer = re.sub(r"[^a-z ]", "", strip_wake(text)[1].lower()).strip()
                    if answer in CONFIRM_WORDS:
                        if self.pending is not None:
                            todo, self.pending = self.pending, None
                            self.mode = "command"
                            results = [run_action(a) for a in todo]
                            log(f"confirmed by voice; ran {[a['action'] for a in todo]}")
                            return {"ok": True, "mode": self.mode, "handled": True, "results": results}
                        self.mode = "command"
                        if self.agent_task_id is not None:
                            self.tasks.update(self.agent_task_id, "running")
                        self.agent.resume_confirmed()
                        log("confirmed by voice; agent continues")
                        return {"ok": True, "mode": self.mode, "handled": True, "results": ["confirmed"]}
                    if answer in CANCEL_WORDS:
                        self.pending = None
                        self.mode = "command"
                        self._drop_waiting_agent("you said no")
                        say("Cancelled")
                        log("confirmation declined")
                        return {"ok": True, "mode": self.mode, "handled": True, "results": ["cancelled"]}
                    return {"ok": True, "mode": self.mode, "handled": False}
            if self.mode == "enrolling" and time.time() - self.last_enroll > ENROLL_IDLE:
                self.mode = "command"
                log("enrollment cancelled (idle); samples kept so far: "
                    f"{self.voice.sample_count() if self.voice else 0}")
            if source == "voice" and audio and (self.mode == "typing" or (self.mode == "command" and WAKE.search(text))):
                text = self._refined(text, audio)
            woke, rest = strip_wake(text)
            if source == "text":
                woke, rest = True, rest if woke else text.strip()

            if self.mode == "enrolling":
                if source != "voice" or not audio:
                    return {"ok": False, "mode": self.mode, "handled": False}
                kept = self.voice.add_sample(audio)
                self.last_enroll = time.time()
                n = self.voice.sample_count()
                log(f"enrollment sample {n}/{self.enroll_target} {'kept' if kept else 'too short, skipped'}")
                if n >= self.enroll_target:
                    for f in ("enroll.npy", "adapted.npy"):
                        (HOME / "voice" / f).unlink(missing_ok=True)  # rebuilt from the new samples
                    cfg = self.voice.finalize()
                    self.mode = "command"
                    log(f"enrollment done: {cfg}")
                    say("Voice saved. I will only listen to you now.")
                return {"ok": True, "mode": self.mode, "handled": True, "kept": kept,
                        "results": [f"sample {n}/{self.enroll_target}"]}
            if self._typing_expired():
                self.mode = "command"
                log("typing mode ended (idle)")
            if self.mode == "typing":
                self.last_typing = time.time()
                if woke and not self.draft_only and not wake_leads(text):
                    woke, rest = False, text.strip()  # mentions Jadoo midway: keep it as dictation
                ok, score = self.voice_ok(source, audio, text)
                edit = drafting.edit_plan(rest if woke else text)
                if not ok and edit is not None and time.time() - self.owner_seen < TYPING_IDLE:
                    # a one-word edit ("clear") is often too short to verify; editing (not sending) is
                    # undoable, so it's trusted once the owner was verified during this typing session
                    ok = True
                if not ok:
                    log(f"ignored (voice mismatch {score}) in typing mode: {text!r}")
                    return {"ok": False, "mode": self.mode, "handled": False, "error": "voice not recognised"}
                # A phrase that is ONLY a control word acts on its own, with or without "Jadoo":
                # people naturally just say "send" when done. Longer sentences are typed as usual.
                if asks_stop(text):
                    log("typing: stopped")
                    return self.go_quiet("stop while typing")
                lowered = re.sub(r"[^a-z ]", "", rest.lower()).strip()
                if lowered.split(" ", 1)[-1] in SEND_WORDS and len(lowered.split()) <= 4:
                    lowered = lowered.split(" ", 1)[-1]  # "Paradev bhej do", "ok send"
                if lowered in SEND_WORDS:
                    press_keys("return")
                    self.recent.add("send", f"sent what was typed in {self.typing_proc or 'the app'}")
                    self.typed_tail = ("", 0.0)
                    self.typed_stack.clear()
                    if self.draft_only or self.typing_proc in MESSAGING_APPS:
                        self.mode = "command"  # a chat message is done once sent
                    # A prompt box (Paradev, Cursor…): stay in typing mode, so the next thing said is the
                    # next prompt, typed in the same place. "stop" (or switching apps) ends it.
                    self.sent_at = time.time()
                    log("typing: sent" + ("" if self.mode == "command" else "; still typing for the next prompt"))
                    return {"ok": True, "mode": self.mode, "handled": True, "results": ["sent"]}
                if lowered in STOP_WORDS:
                    self.mode = "command"
                    log("typing: stopped")
                    return {"ok": True, "mode": self.mode, "handled": True, "results": ["stopped"]}
                if edit is not None:
                    done = []
                    for k in edit:
                        if k == ("scratch",):  # remove the last thing Jadoo typed
                            if self.typed_stack:
                                gone = self.typed_stack.pop()
                                for _ in range(len(gone) + 1):
                                    press_keys("delete")
                                done.append(f"removed {gone!r}")
                            else:
                                press_keys("cmd+z")
                                done.append("undo")
                        elif k == ("polish",):
                            done.append(run_action({"action": "polish_text"}))
                            self.typed_stack.clear()
                        else:
                            press_keys(k)
                            done.append(k)
                    if edit == ["cmd+a", "delete"]:
                        self.typed_stack.clear()
                    self.typed_tail = (self.typed_stack[-1], time.time()) if self.typed_stack else ("", 0.0)
                    log(f"typing: edit {drafting.normalise(rest if woke else text)!r} -> {done}")
                    return {"ok": True, "mode": self.mode, "handled": True, "results": done}
                if not woke and self.draft_only:
                    # a ready draft: anything that isn't send/clear/an edit is a command for Jadoo, not
                    # dropped (14 Dec: "and then show me the MSU count" vanished); draft mode comes back after
                    if not self.ambient_active():
                        log("draft waiting for send/clear/stop (say Jadoo for anything else)")
                        return {"ok": True, "mode": self.mode, "handled": False}
                    log("draft open; treating the phrase as a command")
                again = fast_plan(drafting.normalise(rest if woke else text), {})
                if again and again[0]["action"] == "start_typing" and len(text.split()) <= 4:
                    # "Paradev type" said while typing: put the cursor back in the box, never type the words
                    self.last_typing = time.time()
                    log(f"typing: refocus ({self._refocus()})")
                    return {"ok": True, "mode": self.mode, "handled": True, "results": ["refocused"]}
                if not woke and not self.draft_only:
                    if self.typing_proc and front_process() != self.typing_proc:
                        self.mode = "command"  # the owner switched apps: never type into the wrong one
                        log(f"typing mode ended: {self.typing_proc} is no longer in front")
                        return {"ok": True, "mode": self.mode, "handled": False}
                    chunk, (prev, at) = text.strip(), self.typed_tail
                    if (prev and time.time() - at < 15 and not prev.rstrip().endswith((".", "?", "!"))
                            and chunk[:1].isupper() and not re.match(r"I\b|I'", chunk)):
                        chunk = chunk[0].lower() + chunk[1:]  # the recogniser capitalises every phrase after a pause
                    if "\n" in text and not text.replace("\n", "").strip():
                        # Apple's recogniser turns the spoken "new line" into a real line break, and a
                        # pasted line break does nothing in Slack: press Shift+Enter (never sends) instead
                        for _ in range(text.count("\n")):
                            press_keys("shift+return")
                        log("typing: new line")
                        return {"ok": True, "mode": self.mode, "handled": True, "results": ["new line"]}
                    if re.fullmatch(r"[,.!?;:]+", chunk):
                        press_keys("delete")  # "comma": attach to the word before ("Sleep," not "Sleep ,")
                        type_text(chunk + " ")
                    else:
                        if not self._ready_to_type():
                            say(f"I can't type into {self.typing_proc or 'that app'}")
                            self.mode = "command"
                            return {"ok": False, "mode": self.mode, "handled": True, "error": "no text box focused"}
                        parts = re.split(r"\s*\n\s*", chunk)  # "new line" said mid-sentence
                        for i, part in enumerate(parts):
                            if i:
                                press_keys("shift+return")
                            if part:
                                type_text(part + ("" if i < len(parts) - 1 else " "))
                    self.typed_tail = (chunk, time.time())
                    self.typed_stack.append(chunk)
                    self.recent.add("(dictation)", f"typed into {self.typing_proc}: {text.strip()[:120]!r}")
                    log(f"typed: {text!r}")
                    return {"ok": True, "mode": self.mode, "handled": True, "results": ["typed"]}
                # "Jadoo …" while typing: it's a command, never typed. Leave typing mode for it, but
                # restore it below if the phrase turned out to mean nothing (a mishearing).
                resume_mode = (self.mode, self.draft_only)
                self.mode = "command"

            addressed = woke
            ambient_ok = False
            if not woke:
                if not (self.always and self.mode == "command" and source == "voice"):
                    return {"ok": True, "mode": self.mode, "handled": False}
                rest = text.strip(" ,.!?")
                why = self._ambient_block(rest, audio)
                if why:  # never log what was said: it is usually the owner talking to someone else
                    log(f"ambient: ignored a {len(rest.split())}-word phrase ({why})")
                    return {"ok": True, "mode": self.mode, "handled": False}
                rest = self.asr2.refine(rest, audio, record=False).strip(" ,.!?")  # verified owner; not logged
                ambient_ok = True
            if not rest and locals().get("resume_mode"):  # a bare "Jadoo" while dictating: keep dictating
                self.mode, self.draft_only = locals()["resume_mode"]
                return {"ok": True, "mode": self.mode, "handled": False}
            if not rest:  # just "Jadoo" then a pause: the listener treats the next phrase as the command
                return {"ok": True, "mode": self.mode, "handled": False, "arm": ""}

            resume_mode = locals().get("resume_mode")
            ok, score = (True, "ambient") if ambient_ok else self.voice_ok(source, audio, text)
            if not ok:
                log(f"ignored (voice mismatch {score}): {text!r}")
                self.set_status("rejected", "Not your voice")
                return {"ok": False, "mode": self.mode, "handled": False, "error": "voice not recognised"}

            t0 = time.time()
            ctx = mac_context()
            # A sentence split by a pause arrives as two phrases ("tell me what is" … "Cursor
            # terminal"). If the previous phrase meant nothing and this one follows within a few
            # seconds, decide on both together instead of acting on the second half alone.
            frag = self.fragment
            self.fragment = None
            joined = False
            if frag and addressed and time.time() - frag["at"] < FRAGMENT_JOIN and fast_plan(rest, ctx) is None:
                rest = f"{frag['text']} {rest}"
                joined = True
                log(f"joined split sentence: {rest!r}")
            app_only, words = split_app(rest, ctx.get("running_apps", []))
            arm = app_only if app_only and not words.strip() else None  # "Jadoo, Paradev" + pause
            actions, how = fast_plan(rest, ctx), "fast"
            edit = drafting.edit_plan(rest) if actions is None and (addressed or len(rest.split()) >= 3) else None
            if edit is not None:  # "delete last line" outside typing mode: edit the focused text box
                done = []
                for k in edit:
                    if k == ("polish",):
                        done.append(run_action({"action": "polish_text"}))
                    elif k == ("scratch",):
                        press_keys("cmd+z"); done.append("undo")
                    else:
                        press_keys(k); done.append(k)
                log(f"edit {drafting.normalise(rest)!r} in {ctx.get('frontmost_app')} -> {done}")
                return {"ok": True, "mode": self.mode, "handled": True, "results": done}
            if actions is None and addressed and knowledge.RECALL.fullmatch(rest):
                f = knowledge.facts()
                say(("I remember: " + "; ".join(f[-5:])) if f else "Nothing yet. Say remember, and the fact")
                return {"ok": True, "mode": self.mode, "handled": True, "results": f or ["nothing remembered"]}
            if actions is None and addressed and knowledge.REMEMBER.fullmatch(rest) and not learned.TEACH.fullmatch(rest):
                fact = knowledge.REMEMBER.fullmatch(rest).group(1)
                knowledge.remember(fact)
                self.recent.add(rest, f"remembered: {fact}")
                say("Got it")
                return {"ok": True, "mode": self.mode, "handled": True, "results": [f"remembered: {fact}"]}
            if actions is None and addressed and knowledge.FORGET.fullmatch(rest):  # a fact first; else falls through to shortcuts
                n = knowledge.forget(knowledge.FORGET.fullmatch(rest).group(1))
                if n:
                    say(f"Forgot {n} thing{'s' if n > 1 else ''}")
                    return {"ok": True, "mode": self.mode, "handled": True, "results": [f"forgot {n}"]}
            if actions is None and addressed and routines.parse(rest):  # "every weekday at 9, open Slack"
                r = routines.parse(rest)
                routines.add(r)
                self.recent.add(rest, f"saved routine: {routines.describe(r)}")
                log(f"routine saved: {routines.describe(r)}")
                say("Routine saved")
                return {"ok": True, "mode": self.mode, "handled": True, "results": [routines.describe(r)]}
            if actions is None and addressed and routines.LIST.fullmatch(rest):
                say(routines.listing())
                return {"ok": True, "mode": self.mode, "handled": True, "results": [routines.listing()]}
            if actions is None and addressed and routines.DELETE.fullmatch(rest):
                n = routines.delete(routines.DELETE.fullmatch(rest).group(1))
                say(f"Deleted {n} routine{'s' if n != 1 else ''}" if n else "No routine like that")
                return {"ok": True, "mode": self.mode, "handled": True, "results": [f"deleted {n}"]}
            teach = learned.TEACH.fullmatch(rest) if actions is None and addressed else None
            if teach:  # "when I say focus mode, close Slack and open Paradev"
                name, body = teach.group(1).strip(), teach.group(2).strip()
                try:
                    body_plan = fast_plan(body, ctx) or self.planner.plan(body, dict(ctx, recent=self.recent.text()))
                except PlannerError as e:
                    body_plan = []
                body_plan = [a for a in body_plan if a["action"] != "say"]
                if not body_plan:
                    say("I couldn't work out those steps")
                    return {"ok": False, "mode": self.mode, "handled": True, "error": "no plan for shortcut"}
                learned.remember(name, body_plan, named=True)
                self.recent.add(rest, f"saved shortcut {name!r}: {[a['action'] for a in body_plan]}")
                log(f"shortcut saved: {name!r} -> {json.dumps(body_plan)}")
                say("Saved")
                return {"ok": True, "mode": self.mode, "handled": True, "results": [f"saved shortcut {name}"]}
            if actions is None and addressed and learned.FORGET.fullmatch(rest):
                name = learned.FORGET.fullmatch(rest).group(1)
                gone = learned.forget(name)
                self.recent.add(rest, f"forgot the shortcut {name!r}: it must not be run or recreated unless the owner teaches it again")
                say("Forgotten" if gone else "I don't have that shortcut")
                return {"ok": True, "mode": self.mode, "handled": True, "results": ["forgot" if gone else "not found"]}
            if actions is None and addressed and learned.LIST.fullmatch(rest):
                say(learned.listing())
                return {"ok": True, "mode": self.mode, "handled": True, "results": [learned.listing()]}
            hit = learned.lookup(rest) if actions is None else None
            if hit:
                actions, how = [dict(a) for a in hit[1]], f"learned ({hit[0]})"
            if actions is None and not addressed and len(rest.split()) < AMBIENT_MIN_WORDS:
                log(f"ambient: ignored a {len(rest.split())}-word phrase (too short for Claude)")
                return {"ok": True, "mode": self.mode, "handled": False}
            if actions is None:
                how = "claude" if addressed else "claude (ambient)"
                if addressed:  # ambient: stay invisible until Claude decides it was meant for Jadoo
                    self.set_status("thinking", rest)
                app, action_words = split_app(rest, ctx.get("running_apps", []))
                claude_text = f"App: {app}. Action: {action_words}" if app else rest
                ctx = dict(ctx, screen=screen_snapshot(), recent=self.recent.text(), addressed=addressed)
                try:
                    actions = self.planner.plan(claude_text, ctx)
                    if addressed and refuses(actions):
                        # Haiku said it can't: one second opinion from Sonnet before telling the owner no
                        log(f"planner: Haiku refused ({actions[0].get('text', '')[:80]!r}); asking Sonnet")
                        better = self.planner_hard.plan(claude_text, ctx)
                        if better and not refuses(better):
                            actions, how = better, "claude (sonnet)"
                except PlannerError as e:
                    log(f"planner error for {rest!r}: {e}")
                    say("Sorry, I couldn't think")
                    return {"ok": False, "mode": self.mode, "handled": True, "error": str(e)}
            if not actions and resume_mode:
                self.mode, self.draft_only = resume_mode
                if self.mode == "typing" and not self.draft_only and front_process() == self.typing_proc:
                    type_text(text.strip() + " ")  # it was dictation that mentions Jadoo: type it
                    log(f"typed (mentions Jadoo, not a command): {text!r}")
                    return {"ok": True, "mode": self.mode, "handled": True, "results": ["typed"]}
                log(f"{rest!r} meant nothing; staying in {self.mode} mode")
                return {"ok": True, "mode": self.mode, "handled": False}
            if not actions and not addressed:
                log("ambient: not for Jadoo")
                return {"ok": True, "mode": self.mode, "handled": False}
            if not actions:
                self.fragment = {"text": rest, "at": t0}  # timed from when it was said
            said = [a.get("text", "") for a in actions if a["action"] == "say"]
            if said and all(a["action"] == "say" for a in actions):
                self.set_status("reply", said[0])
            elif actions:
                self.set_status("done", rest)
            # Speak only when there is nothing else to show: a question, a refusal, or an error.
            # A successful action is its own confirmation (and spoken replies get picked up by the mic).
            if any(a["action"] != "say" for a in actions):
                actions = [a for a in actions if a["action"] != "say"]
            results = []
            front = ctx.get("frontmost_app", "")
            for i, a in enumerate(actions):
                # A bare "send" IS the confirmation; anything else irreversible gets asked first.
                risky = None if re.sub(r"[^a-z ]", "", rest.lower()).strip() in SEND_WORDS else plan_risk(a, front)
                if risky:  # stop before an irreversible step; the rest runs after "confirm"
                    self.pending = actions[i:]
                    self.mode = "confirming"
                    self.confirm_since = time.time()
                    say(f"About to {risky}. Confirm?")
                    self.set_status("confirming", f"About to {risky}. Say confirm")
                    log(f"waiting for confirmation: {risky}")
                    break
                if a["action"] == "start_typing" and a.get("app") == "@last":
                    a["app"] = self.last_typing_app or "Paradev"  # "continue": back to the last prompt box
                try:
                    results.append(run_action(a))
                    if a["action"] == "listen_mode":
                        self.always = str(a.get("on", a.get("text", True))).lower() in ("true", "1", "on")
                        enrolled = self.voice is not None and self.voice.enrolled()
                        say(("Okay, I'm listening. No need to say Jadoo" if enrolled else
                             "I need your voice first. Run jadoo enroll") if self.always else "Okay, only when you say Jadoo")
                        continue
                    if a["action"] in ("gold_cx", "pagerduty"):
                        run = self._gold_cx if a["action"] == "gold_cx" else self._pagerduty
                        threading.Thread(target=run, daemon=True).start()
                        say("Checking Gold CX" if a["action"] == "gold_cx" else "Checking the alerts")
                        continue
                    if a["action"] == "cx_issue":  # the draft waits for "send" / edits by voice
                        self.mode, self.draft_only, self.last_typing = "typing", True, time.time()
                        self.typing_proc = process_name("Slack")
                        continue
                    if a["action"] == "agent_task":
                        tid = self.start_agent(a.get("task") or rest, {"screen": ctx.get("screen") or screen_snapshot(),
                                                                       "recent": ctx.get("recent") or self.recent.text(),
                                                                       "facts": knowledge.for_prompt()})
                        results[-1] = f"task {tid} " + ("queued" if self.tasks.get(tid)["state"] == "queued" else "started")
                        continue
                    if a["action"] == "tasks_status":
                        say(self.tasks.summary())
                        results[-1] = self.tasks.summary()
                        continue
                    if a["action"] == "cancel_task":
                        n = int(a.get("id") or 0)
                        task = self.tasks.get(n)
                        if task and task["state"] in ("queued", "running", "needs_confirm"):
                            self.agent_queue = [q for q in self.agent_queue if q[0] != n]
                            if n == self.agent_task_id:
                                if self.agent.running:
                                    self.agent.stop()
                                else:  # it was waiting for an OK: free the queue now
                                    if self.mode == "confirming":
                                        self.mode = "command"
                                    self._drop_waiting_agent("cancelled by voice")
                            self.tasks.update(n, "cancelled", "cancelled by voice")
                            results[-1] = f"cancelled task {n}"
                        else:
                            say(f"No running task {n}")
                            results[-1] = f"no running task {n}"
                        continue
                    if a["action"] in ("schedule_standup", "standup_now"):
                        say(results[-1][0].upper() + results[-1][1:])
                        continue
                    if a["action"] == "dismiss_tasks":
                        n = self.tasks.dismiss()
                        log(f"dismissed {n} task rows")
                        continue
                    if a["action"] == "island_position":
                        self.island = "bottom" if str(a.get("where", "")).lower().startswith("b") else "top"
                        log(f"island moved to the {self.island}")
                        continue
                    if a["action"] == "slack_activity":
                        what = results[-1].split(": ", 1)[-1]
                        self.tasks.add("cx_session", f"Activity {a.get('n', 1)}: {what} (Claude in Cursor)")
                        say(f"{what}. Claude is on it")
                        continue
                    if a["action"] == "slack_do" and a.get("op") == "edit_last":
                        # the edit box is open: what he says next is typed into it; "save"/"send" saves
                        self.mode, self.draft_only, self.last_typing = "typing", False, time.time()
                        self.typing_proc, self.typed_tail = process_name("Slack"), ("", 0.0)
                        self.typed_stack.clear()
                        continue
                    if a["action"] in ("start_typing", "slack_message"):  # slack: the draft waits for "send"
                        if a["action"] == "start_typing":
                            self.last_typing_app = a.get("app") or "Paradev"
                        self.typed_tail = ("", 0.0)
                        self.typed_stack.clear()
                        self.mode = "typing"
                        self.last_typing = time.time()
                        if a["action"] == "slack_message" and not a.get("text") and not a.get("dictate"):
                            continue  # "open chat with X": just opened, nothing typed from now on
                        # a Slack message with text is a ready draft (only send/edit); without text the
                        # owner dictates it now, phrase by phrase, typed straight into the box
                        self.draft_only = a["action"] == "slack_message" and bool(a.get("text"))
                        self.typing_proc = process_name(a.get("app") or ("Slack" if a["action"] == "slack_message" else "Paradev"))
                except Exception as e:
                    results.append(f"ERROR {a['action']}: {e}")
                    app = a.get("app")
                    if "permission" in str(e).lower():
                        say("I need permission to control your Mac")
                    else:
                        say(f"{app} didn't open" if app and "no window" in str(e) else "Something went wrong")
                    break
            log(f"{rest!r} -> {json.dumps(actions)} via {how} in {time.time() - t0:.1f}s; results={results}; voice={score}")
            if actions and not any(a["action"] == "agent_task" for a in actions):
                self.recent.add(rest, f"{how}: " + "; ".join(str(r) for r in results))
            if (how == "claude" and addressed and not joined and self.mode == "command" and results and len(results) == len(actions)
                    and not any(str(r).startswith("ERROR") for r in results) and learned.learnable(rest, actions)):
                log(f"learned {learned.remember(rest, actions)!r} -> {[a['action'] for a in actions]}")
            if (resume_mode and resume_mode[0] == "typing" and actions and self.mode == "command"
                    and all(x["action"] in ("slack_mention", "polish_text", "type_text") or
                            (x["action"] == "press_keys" and "return" not in x.get("keys", "")) for x in actions)):
                self.mode, self.draft_only = resume_mode  # back to dictating in the same box
                self.last_typing = time.time()
            out = {"ok": True, "mode": self.mode, "handled": True, "results": results,
                   "seconds": round(time.time() - t0, 1)}
            if arm and self.mode != "typing":
                out["arm"] = arm
            elif actions and self.mode == "command" and not any(str(r).startswith("ERROR") for r in results):
                self.followup_until = time.time() + FOLLOWUP  # keep listening without "Jadoo"
                out["followup"] = FOLLOWUP
            return out


def serve() -> None:
    # Inherited from an Electron parent (e.g. a terminal inside Paradev/VS Code), this variable
    # makes every Electron app Jadoo opens (Cursor, Slack, VS Code…) start as plain Node and never
    # show a window. Never pass it on.
    os.environ.pop("ELECTRON_RUN_AS_NODE", None)
    tok = token()
    brain = Brain()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorised(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-Jadoo-Token", ""), tok)

        def do_GET(self):
            if self.path == "/health" and self._authorised():
                st = dict(brain.status)
                if brain.agent.running and brain.mode == "command" and st.get("state") not in ("reply", "thinking"):
                    st = {"state": "working", "text": brain.agent.task}
                elif brain.mode == "confirming":
                    st = {"state": "confirming", "text": st.get("text", "")}
                elif brain.mode == "typing":
                    app = {"Superset": "Paradev"}.get(brain.typing_proc, brain.typing_proc or "the app")
                    st = {"state": "typing", "text": f"Draft in {app}: say send, or tell me what to change"
                          if brain.draft_only else f"Typing into {app}… say send when done"}
                elif brain.mode == "asr":
                    cur = brain.asr.current()
                    st = {"state": "enrolling", "text": f"Read {brain.asr.pos + 1}/{len(brain.asr.queue)}: {cur['text']}"
                          if cur else "Done"}
                elif brain.mode == "enrolling":
                    st = {"state": "enrolling", "text": "Recording your voice"}
                elif time.time() - st.get("at", 0) > 6 and st.get("state") in ("reply", "done", "rejected", "error"):
                    st = {"state": "idle", "text": ""}
                return self._send(200, {"ok": True, "mode": brain.mode, "status": st, "tasks": brain.tasks.visible(),
                                         "listen": max(0.0, round(brain.followup_until - time.time(), 1)),
                                         "always": brain.ambient_active(), "island": brain.island})
            self._send(404, {"ok": False})

        def do_POST(self):
            if not self._authorised():
                return self._send(403, {"ok": False})
            if self.path == "/asr":
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                return self._send(200, brain.asr_record(str(body.get("action", "status")), body.get("ids")))
            if self.path == "/enroll":
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                return self._send(200, brain.enroll(str(body.get("action", "status")), int(body.get("count", 10))))
            if self.path != "/utterance":
                return self._send(404, {"ok": False})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                text = str(body.get("text", ""))[:2000]
                source = "voice" if body.get("source") == "voice" else "text"
                self._send(200, brain.handle(text, source, body.get("audio")))
            except Exception as e:
                log(f"error: {e}")
                self._send(500, {"ok": False, "error": str(e)})

        def log_message(self, *args):  # quiet default access log
            pass

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    log(f"brain listening on 127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    finally:
        brain.planner.close()


if __name__ == "__main__":
    sys.exit(serve())
