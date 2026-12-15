"""Jadoo unit tests: everything that decides WHAT Jadoo does, without touching the Mac.

    jadoo/.venv/bin/python -m unittest discover -s jadoo/tests -v

Private state (~/.jadoo contacts, learned shortcuts, routines) is redirected to a temp folder.
Real GUI behaviour is tested by hand per skills/jadoo-extend (own Slack DM, scratch TextEdit).
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))

import contacts  # noqa: E402
import asr_hybrid  # noqa: E402
import drafting  # noqa: E402
import fastpath  # noqa: E402
import guard  # noqa: E402
import learned  # noqa: E402
import routines  # noqa: E402
import server  # noqa: E402

server.log = lambda msg: None  # tests must never write into the real ~/.jadoo/jadoo.log

TMP = Path(tempfile.mkdtemp(prefix="jadoo-tests-"))
server.HOME = TMP  # rejected-voice samples, recent memory etc. never land in the real ~/.jadoo
contacts.FILE = TMP / "contacts.json"
learned.FILE = TMP / "learned.json"
routines.FILE = TMP / "routines.json"
contacts.FILE.write_text(json.dumps({"slack_team": "T000", "contacts": [
    {"name": "Hrutvik Jagtap", "slack": "U001", "say": ["rutvik", "hrutvik", "ritwik"]},
    {"name": "Dhwaj Singhal", "slack": "U002", "say": ["dhwaj"]},
    {"name": "Me (my own DM)", "slack": "U003", "say": ["me", "myself"]},
    {"name": "#gold_backend_devs", "slack": "C001", "channel": True, "say": ["gold backend dev", "gold backend"]},
]}))
RUNNING = ["Google Chrome", "Superset", "Slack", "Spotify", "Terminal", "Cursor"]


def plan(text):
    return fastpath.fast_plan(text, {"running_apps": RUNNING})


def brief(actions):
    return [(a["action"], a.get("app") or a.get("to") or a.get("command"), a.get("target") or a.get("mode") or a.get("text"))
            for a in actions] if actions else actions


class WakeWord(unittest.TestCase):
    def test_variants(self):
        for said, rest in [("Hey Jadoo, open settings", "open settings"), ("Jadu open chrome", "open chrome"),
                           ("Jaadu start typing", "start typing"), ("Jadooo open chrome", "open chrome"),
                           ("hey ja do move slack", "move slack"), ("judo send", "send"),
                           ("Something like Jaadu Jaadu open by", "open by"), ("Jadoo.", "")]:
            self.assertEqual(server.strip_wake(said), (True, rest), said)

    def test_not_woken(self):
        for said in ("hello how are you", "Jada open", "the judge said"):
            self.assertFalse(server.strip_wake(said)[0], said)

    def test_stop(self):
        self.assertTrue(server.woke_stop("Jadoo stop"))
        self.assertFalse(server.woke_stop("stop"))
        self.assertFalse(server.woke_stop("Jadoo stop the music please and then open chrome"))


class FastPath(unittest.TestCase):
    def test_app_first_grammar(self):
        self.assertEqual(brief(plan("Paradise, type")), [("start_typing", "Paradev", None)])
        self.assertEqual(brief(plan("chrome monitor")), [("open_app", "Google Chrome", None),
                                                        ("move_window", "Google Chrome", "monitor")])
        self.assertEqual(brief(plan("Slack full screen")), [("window_size", "Slack", "full_screen")])
        self.assertEqual(brief(plan("Slack close")), [("quit_app", "Slack", None)])
        self.assertIsNone(plan("Paradev, open settings"))  # goes to Claude with the app identified

    def test_typing_follows_front_app(self):
        ctx = lambda front: {"running_apps": RUNNING, "frontmost_app": front}
        self.assertEqual(fastpath.fast_plan("type", ctx("Google Chrome")), [{"action": "start_typing", "app": "Google Chrome"}])
        self.assertEqual(fastpath.fast_plan("type", ctx("Slack")), [{"action": "start_typing", "app": "Paradev"}])
        self.assertEqual(fastpath.fast_plan("type", ctx("Paradev")), [{"action": "start_typing", "app": "Paradev"}])

    def test_typing_defaults_to_paradev(self):
        for said in ("type", "start typing", "I want to give a prompt", "type in paradev please"):
            self.assertEqual(brief(plan(said)), [("start_typing", "Paradev", None)], said)

    def test_app_mishearings(self):
        self.assertEqual(brief(plan("bring para to laptop")), [("move_window", "Paradev", "laptop")])
        self.assertEqual(brief(plan("open kar in the monitor")), [("open_app", "Cursor", None),
                                                                ("move_window", "Cursor", "monitor")])

    def test_slack(self):
        self.assertEqual(brief(plan("Slack, Rutvik, can you check the UAE orders")),
                         [("slack_message", "Hrutvik Jagtap", "can you check the UAE orders")])
        self.assertEqual(brief(plan("tell gold backend dev that I am deploying V42 now")),
                         [("slack_message", "#gold_backend_devs", "I am deploying V42 now")])
        self.assertEqual(brief(plan("message ritwik are you free")), [("slack_message", "Hrutvik Jagtap", "are you free")])
        self.assertIsNone(plan("message Ramesh hello"))  # unknown person -> Claude says so

    def test_media(self):
        self.assertEqual(brief(plan("stop the music")), [("media", "pause", None)])
        self.assertEqual(brief(plan("Spotify, pause")), [("media", "Spotify", None)])
        self.assertEqual(brief(plan("skip")), [("media", "next", None)])
        self.assertIsNone(plan("play roots on spotify"))  # a specific song -> agent

    def test_arrange(self):
        self.assertEqual(brief(plan("paradev on the monitor, slack and chrome on the laptop")), [
            ("open_app", "Paradev", None), ("move_window", "Paradev", "monitor"),
            ("open_app", "Slack", None), ("move_window", "Slack", "laptop"), ("window_size", "Slack", "left"),
            ("open_app", "Google Chrome", None), ("move_window", "Google Chrome", "laptop"),
            ("window_size", "Google Chrome", "right")])
        self.assertEqual(brief(plan("spotify on the left, chrome on the right")), [
            ("open_app", "Spotify", None), ("window_size", "Spotify", "left"),
            ("open_app", "Google Chrome", None), ("window_size", "Google Chrome", "right")])
        self.assertIsNone(plan("spotify on the left, ramesh on the right"))


class Knowledge(unittest.TestCase):
    def test_remember_and_forget(self):
        import knowledge
        with mock.patch.object(knowledge, "FILE", TMP / "knowledge.md"):
            (TMP / "knowledge.md").unlink(missing_ok=True)
            self.assertTrue(knowledge.REMEMBER.fullmatch("remember that my standup is at 11"))
            knowledge.remember("my standup is at 11")
            knowledge.remember("wealth stage pipeline is github.com/x/actions")
            self.assertEqual(knowledge.forget("the standup"), 1)
            self.assertEqual(len(knowledge.facts()), 1)

    def test_draft_phrases(self):
        for said in ("the draft in slack", "open the draft", "show me my draft"):
            self.assertEqual(plan(said), [{"action": "cx_issue", "issue": "latest"}], said)


class TaskTracker(unittest.TestCase):
    def test_phrases(self):
        for said in ("what are my tasks", "task status", "whats running", "how are my tasks going", "show tasks"):
            self.assertEqual(plan(said), [{"action": "tasks_status"}], said)
        self.assertEqual(plan("cancel task 3"), [{"action": "cancel_task", "id": "3"}])

    def test_lifecycle(self):
        import tasks as tasks_mod
        with mock.patch.object(tasks_mod, "FILE", TMP / "tasks.json"):
            (TMP / "tasks.json").unlink(missing_ok=True)
            t = tasks_mod.Tasks()
            a = t.add("agent", "open wikipedia")
            b = t.add("agent", "open hacker news", state="queued")
            self.assertEqual([x["state"] for x in t.visible()], ["running", "queued"])
            t.update(a, "done", "opened it")
            t.update(b, "running")
            self.assertIn("task 2 running", t.summary())
            self.assertEqual(t.get(a)["result"], "opened it")


class GoldCX(unittest.TestCase):
    def test_phrases(self):
        for said in ("gold cx", "Gold C.X.", "gold see ex", "check gold cx issues"):
            self.assertEqual(brief(plan(said)), [("gold_cx", None, None)], said)
        for said, n in (("issue 666", "666"), ("issue 12666", "12666"), ("open issue 1 2 6 6 6", "12666"),
                        ("ticket number 659", "659")):
            self.assertEqual(plan(said), [{"action": "cx_issue", "issue": n}], said)

    def test_find_issue(self):
        import actions
        state = TMP / "gold-cx.json"
        state.write_text(json.dumps({"channel": "C1", "issues": [
            {"jira": "AS-12666", "ts": "1.1"}, {"jira": "AS-12659", "ts": "1.2"}, {"jira": "AS-12566", "ts": "1.3"}]}))
        with mock.patch.object(actions, "CX_STATE", state), \
                mock.patch.object(actions, "PD_STATE", Path(TMP) / "no-pagerduty.json"):
            self.assertEqual(actions.find_cx_issue("12666")["jira"], "AS-12666")
            self.assertEqual(actions.find_cx_issue("659")["jira"], "AS-12659")
            self.assertIsNone(actions.find_cx_issue("66"))   # ambiguous: AS-12666 and AS-12566
            self.assertIsNone(actions.find_cx_issue("6"))    # too short


class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        inner = json.dumps({"snapshot_id": "s0000009f", "tree_markdown":
                            '- [12] AXButton "Send now" [actions=[press]]\n- [13] AXButton "Bold"\n- [14] AXLink "Search results"\n'
                            '- [15] AXTextArea "Reply to thread in gold-cx" [actions=[press]]\n- [16] AXButton "Reply in thread"'})
        browser = json.dumps({"page": '- button "Delete repository" [ref=e42]\n- link "Docs" [ref=e43]'})
        cls.transcripts = []
        for esc in (1, 2):
            body = [inner, browser] if esc == 1 else [json.dumps(inner), json.dumps(browser)]
            f = TMP / f"t{esc}.jsonl"
            f.write_text(json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "content": [{"type": "text", "text": b}]} for b in body]}}) + "\n")
            cls.transcripts.append(str(f))

    def risk(self, tool, args, app=""):
        with mock.patch.object(guard, "app_of", return_value=app):
            return [guard.risk(tool, dict(args, pid=1), t) for t in self.transcripts]

    def test_blocks(self):
        for tool, args, app in [("press_key", {"key": "return"}, "Slack"), ("hotkey", {"keys": ["cmd", "return"]}, "Google Chrome"),
                                ("click", {"element_token": "s0000009f:12"}, ""), ("browser_click", {"ref": "e42"}, ""),
                                ("type_text", {"text": "a\nb"}, "Slack"), ("invoke_menu", {"path": ["Message", "Delete message"]}, "Slack"),
                                ("run_steps", {"steps": [{"tool": "press_key", "args": {"key": "return"}}]}, "Slack")]:
            self.assertTrue(all(self.risk(tool, args, app)), f"{tool} {args} {app}")

    def test_allows(self):
        for tool, args, app in [("press_key", {"key": "return"}, "Google Chrome"), ("click", {"element_token": "s0000009f:13"}, ""),
                                ("click", {"element_token": "s0000009f:14"}, ""), ("browser_click", {"ref": "e43"}, ""),
                                ("type_text", {"text": "hi there"}, "Slack"), ("invoke_menu", {"path": ["Edit", "Select All"]}, "TextEdit"), ("invoke_menu", {"path": ["Edit", "Delete"]}, "TextEdit"),
                                ("click", {"element_token": "s0000009f:15"}, "Slack"),   # clicking INTO the reply box
                                ("click", {"element_token": "s0000009f:16"}, "Slack")]:  # opening a thread
            self.assertFalse(any(self.risk(tool, args, app)), f"{tool} {args} {app}")

    def test_only_crucial_words(self):
        for label in ("Send now", "Delete message", "Post", "Merge pull request", "Pay", "Submit"):
            self.assertTrue(guard.RISKY_LABEL.search(label), label)
        for label in ("Remove", "Archive", "Approve", "Discard draft", "Edit message", "Reply", "Accept", "Leave channel"):
            self.assertFalse(guard.RISKY_LABEL.search(label), label)

    def test_tier1_rules(self):
        self.assertFalse(server.plan_risk({"action": "menu_click", "path": ["Edit", "Delete"]}, "TextEdit"))  # text edit
        self.assertTrue(server.plan_risk({"action": "menu_click", "path": ["File", "Move to Trash"]}, "Finder"))
        self.assertTrue(server.plan_risk({"action": "press_keys", "keys": "return", "app": "Slack"}, ""))
        self.assertFalse(server.plan_risk({"action": "press_keys", "keys": "return", "app": "Google Chrome"}, ""))
        self.assertFalse(server.plan_risk({"action": "open_app", "app": "Slack"}, ""))


class Echo(unittest.TestCase):
    def test_echo(self):
        with mock.patch.dict(server.LAST_SAID, {"text": "Saved, say gold research", "at": time.time()}):
            self.assertFalse(server.Brain.is_echo(None, "Jadoo gold research"))  # the owner, not an echo
            self.assertTrue(server.Brain.is_echo(None, "Saved say gold research"))
        with mock.patch.dict(server.LAST_SAID, {"text": "Google Chrome didn't open", "at": time.time()}):
            self.assertTrue(server.Brain.is_echo(None, "Jadoo Google Chrome didn't open"))


class VoiceTrust(unittest.TestCase):
    """A too-short control word (score None) counts only right after the owner was verified."""
    def brain(self, verify_result, owner_seen):
        b = server.Brain.__new__(server.Brain)
        b.voice_ready = mock.Mock(wait=lambda timeout: True)
        b.voice = mock.Mock(enrolled=lambda: True, verify=lambda path: verify_result)
        b.owner_seen = owner_seen
        b.voice.ADAPT_MIN = 0.5
        return b

    def test_short_send_after_owner(self):
        wav = TMP / "a.wav"; wav.write_bytes(b"x")
        b = self.brain((False, None), time.time() - 10)
        self.assertTrue(b.voice_ok("voice", str(wav), "send")[0])
        self.assertTrue(b.voice_ok("voice", str(wav), "laptop")[0])   # any too-short follow-up in the window
        b = self.brain((False, None), time.time() - 600)
        self.assertFalse(b.voice_ok("voice", str(wav), "send")[0])  # owner not seen recently
        b = self.brain((False, 0.12), time.time() - 10)
        self.assertFalse(b.voice_ok("voice", str(wav), "send")[0])  # judged and not the owner


class Fixes1214(unittest.TestCase):
    def test_no_learning_complaints(self):
        acts = [{"action": "open_app", "app": "Google Chrome"}, {"action": "move_window", "target": "monitor"}]
        self.assertFalse(learned.learnable("I can't see chrome on monitor", acts))
        self.assertFalse(learned.learnable("permission granted", [{"action": "move_window", "target": "monitor"}]))
        self.assertTrue(learned.learnable("open chrome on monitor", acts))

    def test_smaller_centre(self):
        self.assertEqual(fastpath.fast_plan("make it smaller", {}), [{"action": "window_size", "mode": "center"}])
        self.assertEqual(fastpath.fast_plan("smaller centre", {}), [{"action": "window_size", "mode": "center"}])


class DraftEditing(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(drafting.edit_plan("Clear clear"), ["cmd+a", "delete"])  # 14 Dec: was typed
        self.assertEqual(drafting.edit_plan("delete the last three words"), ["option+delete"] * 3)
        self.assertEqual(drafting.edit_plan("scratch that"), [("scratch",)])
        self.assertEqual(drafting.edit_plan("new line"), ["shift+return"])

    def test_spoken_new_line_and_fillers(self):  # 14 Dec: "new line" arrived as "\n"; "can you clear the last word" typed
        self.assertEqual(drafting.edit_plan("\n"), ["shift+return"])
        self.assertEqual(drafting.edit_plan("Can you clear the last word"), ["option+delete"])
        self.assertEqual(drafting.edit_plan("now delete last line"), ["cmd+shift+left", "delete", "delete"])

    def test_dictation_is_not_a_command(self):
        for s in ("Hi team I am taking leave today", "delete the file from the server", "clear the cache on prod"):
            self.assertIsNone(drafting.edit_plan(s), s)

    def test_edit_is_not_forget_shortcut(self):  # 14 Dec: "delete last line" -> "I don't have that shortcut"
        self.assertIsNone(learned.FORGET.fullmatch("delete last line"))
        self.assertTrue(learned.FORGET.fullmatch("forget focus mode"))
        self.assertTrue(learned.FORGET.fullmatch("delete the shortcut focus mode"))

    def test_restart(self):
        for s in ("Jadoo restart", "Restart Jadoo", "restart yourself"):
            self.assertTrue(server.asks_restart(s), s)
        for s in ("restart", "we need to restart the server"):
            self.assertFalse(server.asks_restart(s), s)


class SecondPassChoice(unittest.TestCase):  # cases from the 14 Dec benchmark
    def test_english_uses_whisper(self):
        self.assertEqual(asr_hybrid.choose("Open Grahana", "Open Grafana."), "Open Grafana.")

    def test_hinglish_keeps_apple(self):
        self.assertEqual(asr_hybrid.choose("Yeh Kaam kal tak Ho Jayega", "यह काम कल तक हो जाएगा."), "Yeh Kaam kal tak Ho Jayega")
        self.assertEqual(asr_hybrid.choose("Kya scene Hai Sab Theek hain na", "There is a scene. Thanks."),
                         "Kya scene Hai Sab Theek hain na")

    def test_no_invented_words(self):  # 14 Dec: a bare "Jadoo" came back as "Jadoo, Close, Like."
        self.assertEqual(asr_hybrid.choose("Jadoo", "Jadoo, close, like, close the window and go back to Slack now."), "Jadoo")

    def test_never_invents_wake_word(self):  # the vocabulary hint once leaked "Jadoo," into a sentence
        self.assertNotIn("Jadoo", asr_hybrid.choose("open the monitor settings", "Jadoo, open the monitor settings."))


class SlackFixes1214(unittest.TestCase):
    def test_shift_enter_needs_no_confirm(self):  # 10:23 "move to a new line" asked to confirm a send
        self.assertIsNone(server.plan_risk({"action": "press_keys", "keys": "shift+return", "app": "Slack"}, "Slack"))
        self.assertTrue(server.plan_risk({"action": "press_keys", "keys": "return", "app": "Slack"}, "Slack"))

    def test_slack_shortcuts(self):
        for said, op in [("show me the activity", "activity"), ("Activity DAB on Slack", "activity"),
                         ("mark everything as read", "mark_all_read"), ("edit that message", "edit_last"),
                         ("show unreads", "unreads")]:
            self.assertEqual(fastpath.fast_plan(said, {}), [{"action": "slack_do", "op": op}], said)

    def test_strike_first_line(self):
        self.assertEqual(drafting.edit_plan("strike through the first line"),
                         ["cmd+up", "cmd+shift+right", "cmd+shift+x", "cmd+down"])

    def test_waiting_task_never_blocks_queue(self):  # task 82 blocked 83-86 for six hours
        b = server.Brain.__new__(server.Brain)
        b.agent = mock.Mock(running=False)
        b.agent_task_id, b.mode, b.agent_queue = 82, "command", []
        b.tasks = mock.Mock(get=lambda n: {"state": "needs_confirm"})
        started = []
        b._next_agent = lambda: started.append("next")
        b._drop_waiting_agent("its confirmation expired")
        self.assertEqual(started, ["next"])


class SlackActivity(unittest.TestCase):
    def test_phrases(self):
        for said, n in [("check activity number 2", 2), ("please check this activity number 3", 3), ("second activity", 2)]:
            self.assertEqual(fastpath.fast_plan(said, {}), [{"action": "slack_activity", "n": n}], said)
        self.assertEqual(fastpath.fast_plan("show me the activity", {}), [{"action": "slack_do", "op": "activity"}])
        self.assertEqual(fastpath.fast_plan("Check Activity No. 1 on Slack", {}), [{"action": "slack_activity", "n": 1}])
        self.assertIsNone(fastpath.fast_plan("Start", {}))  # 16:50: a bare "Start" started Spotify

    def test_spoken_summary(self):
        import actions
        self.assertEqual(actions.activity_summary("New mention from Chethan Chowdry in thread in #gold-cx: any update. At 1:15 PM."),
                         "Chethan Chowdry in #gold-cx")
        self.assertEqual(actions.activity_summary("New message from Mohd Haider Raza in @Mohd Haider Raza: Hi. At 4:11 PM."),
                         "DM from Mohd Haider Raza")


class IslandAndTasks(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual(fastpath.fast_plan("clear tasks", {}), [{"action": "dismiss_tasks"}])
        self.assertEqual(fastpath.fast_plan("move yourself to the bottom", {}), [{"action": "island_position", "where": "bottom"}])
        self.assertNotEqual(fastpath.fast_plan("move it to the bottom", {}), [{"action": "island_position", "where": "bottom"}])

    def test_dismiss_keeps_a_working_agent(self):
        import tasks as tasks_mod
        with mock.patch.object(tasks_mod, "FILE", TMP / "tasks-dismiss.json"):
            t = tasks_mod.Tasks()
            t.items = []
            a = t.add("agent", "clicking something")              # really working: stays
            s = t.add("cx_session", "Activity 1 (Claude in Cursor)")  # stuck "running" for days: goes
            self.assertEqual(t.dismiss(), 1)
            self.assertEqual([r["id"] for r in t.visible()], [a])


class StandupRoutine(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual(fastpath.fast_plan("every day at 11:45, send my standup to Slack", {}),
                         [{"action": "schedule_standup", "time_": "11:45"}])
        self.assertEqual(fastpath.fast_plan("every day at 11.45 am standup to my slack", {}),
                         [{"action": "schedule_standup", "time_": "11:45am"}])
        self.assertEqual(fastpath.fast_plan("send my standup now", {}), [{"action": "standup_now"}])
        self.assertEqual(fastpath.fast_plan("stop the daily standup", {}), [{"action": "schedule_standup", "off": True}])


class StopTyping(unittest.TestCase):  # 14–16 Dec: "Stop Jadoo", "Close", "Charu stop" were typed
    def test_stop_phrases(self):
        for s in ("Stop Jadoo", "Jadoo stop", "Close", "Charu stop", "stop listening", "bas", "ruk ja", "Done."):
            self.assertTrue(server.asks_stop(s), s)

    def test_dictation_is_not_stop(self):
        for s in ("we need to stop the deployment", "close the ticket after review", "the bus stop is near"):
            self.assertFalse(server.asks_stop(s), s)

    def test_stop_goes_quiet_until_jadoo(self):  # 16 Dec: after "Jadoo stop" the island kept listening
        b = server.Brain.__new__(server.Brain)
        b.agent = mock.Mock(running=False)
        b.agent_queue, b.tasks, b.mode, b.followup_until = [], mock.Mock(), "command", time.time() + 20
        b.always, b.quiet = True, False
        b.voice = mock.Mock(enrolled=lambda: True)
        b.status = {}
        with mock.patch.object(server, "run_action", lambda a: "paused"):
            b.go_quiet("Jadoo stop")
        self.assertEqual((b.quiet, b.followup_until, b.status["state"]), (True, 0.0, "idle"))
        self.assertFalse(b.ambient_active())  # nothing without "Jadoo" until he says it again

    def test_typing_ends_soon_after_send(self):
        b = server.Brain.__new__(server.Brain)
        b.mode, b.last_typing, b.sent_at = "typing", time.time() - 40, time.time() - 40
        self.assertTrue(b._typing_expired())          # 40 s after a send
        b.sent_at = 0
        self.assertFalse(b._typing_expired())         # still dictating: 5 min allowed


class ModelChoice(unittest.TestCase):
    def test_defaults_are_small(self):
        import models
        with mock.patch.object(models, "OVERRIDES", TMP / "no-models.json"):
            self.assertEqual(models.model("planner"), "haiku")
            self.assertEqual(models.model("session"), "sonnet")
            self.assertNotIn("opus", {models.model(j) for j in models.DEFAULTS})

    def test_refusal_goes_to_sonnet(self):
        self.assertTrue(server.refuses([{"action": "say", "text": "Leave tracker isn't in your Slack contacts, so I can't."}]))
        self.assertFalse(server.refuses([{"action": "say", "text": "It's 6:41 AM in Dubai."}]))

    def test_schema_offers_every_window_mode(self):  # "center" was missing from 14 to 16 Dec
        import planner
        modes = planner.ACTION_SCHEMA["properties"]["actions"]["items"]["properties"]["mode"]["enum"]
        self.assertIn("center", modes)


class Clipboard(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual(fastpath.fast_plan("clipboard history", {}), [{"action": "clipboard_history"}])
        self.assertEqual(fastpath.fast_plan("paste the second last copied item", {}), [{"action": "clipboard_paste", "n": 2}])
        self.assertEqual(fastpath.fast_plan("search clipboard for invoice", {}),
                         [{"action": "clipboard_history", "search": "invoice"}])


class SlackCompose(unittest.TestCase):
    def test_phrases(self):
        self.assertEqual(fastpath.fast_plan("tag wealth and lending devs", {}),
                         [{"action": "slack_mention", "name": "wealth and lending devs"}])
        self.assertEqual(fastpath.fast_plan("cc and tag Hrutvik", {}), [{"action": "slack_mention", "name": "hrutvik"}])
        for c in ("fix the grammar", "reframe the message", "make the english better", "polish it"[:-3]):
            self.assertEqual(fastpath.fast_plan(c, {}), [{"action": "polish_text"}], c)

    def test_shift_enter_is_safe(self):
        self.assertIsNone(guard.risk("press_key", {"keys": ["shift", "return"], "app": "Slack"}, ""))


class Ambient(unittest.TestCase):
    """No "Jadoo": only the owner's clearly verified voice, never without a voiceprint or in a call."""
    def brain(self, verify_result, enrolled=True, always=True):
        b = server.Brain.__new__(server.Brain)
        b.always = always
        b.voice = mock.Mock(enrolled=lambda: enrolled, verify=lambda path: verify_result)
        return b

    def test_block(self):
        wav = TMP / "amb.wav"; wav.write_bytes(b"x")
        with mock.patch.object(server, "in_call", lambda: False):
            self.assertIsNone(self.brain((True, 0.7))._ambient_block("open slack", str(wav)))
            self.assertEqual(self.brain((False, 0.2))._ambient_block("open slack", str(wav)), "not the owner")
            self.assertEqual(self.brain((False, None))._ambient_block("send", str(wav)), "too short to verify")
            self.assertEqual(self.brain((True, 0.7), enrolled=False)._ambient_block("open slack", str(wav)), "no voiceprint")
            self.assertEqual(self.brain((True, 0.7), always=False)._ambient_block("open slack", str(wav)), "ambient off")
        with mock.patch.object(server, "in_call", lambda: True):
            self.assertEqual(self.brain((True, 0.7))._ambient_block("open slack", str(wav)), "in a call")

    def test_phrases(self):
        self.assertEqual(fastpath.fast_plan("always listen", {}), [{"action": "listen_mode", "on": True}])
        self.assertEqual(fastpath.fast_plan("I'm going into a meeting", {}), [{"action": "listen_mode", "on": False}])
        self.assertEqual(fastpath.fast_plan("only when I call you", {}), [{"action": "listen_mode", "on": False}])


class Dictation(unittest.TestCase):
    def test_wake_must_lead_while_typing(self):
        self.assertTrue(server.wake_leads("Jadoo send"))
        self.assertTrue(server.wake_leads("hey Jadoo, stop"))
        self.assertFalse(server.wake_leads("right now I need to say Jaadu Bara Dev"))

    def test_continue_last_prompt(self):
        for c in ("continue typing", "one more prompt", "add to the prompt", "keep typing"):
            self.assertEqual(fastpath.fast_plan(c, {}), [{"action": "start_typing", "app": "@last"}], c)


class Learned(unittest.TestCase):
    def setUp(self):
        learned.FILE.unlink(missing_ok=True)

    def test_learnable(self):
        self.assertTrue(learned.learnable("open paradev settings", [{"action": "menu_click"}]))
        self.assertFalse(learned.learnable("search this on youtube", [{"action": "open_url"}]))
        self.assertFalse(learned.learnable("message rutvik hi", [{"action": "slack_message"}]))
        self.assertFalse(learned.learnable("sachin", [{"action": "press_keys"}]))      # misheard word + keypress
        self.assertFalse(learned.learnable("open settings", [{"action": "press_keys"}]))
        self.assertFalse(learned.learnable("monitor", [{"action": "move_window"}]))    # single word

    def test_replay_and_forget(self):
        learned.remember("open the Wikipedia page for gold", [{"action": "open_url", "url": "u"}])
        self.assertEqual(learned.lookup("please open the wikipedia page for gold")[1], [{"action": "open_url", "url": "u"}])
        self.assertTrue(learned.forget("open the wikipedia page for gold"))
        self.assertIsNone(learned.lookup("open the wikipedia page for gold"))
        self.assertFalse(learned.learnable("open the wikipedia page for gold", [{"action": "open_url"}]))
        learned.remember("open the wikipedia page for gold", [{"action": "open_url"}], named=True)  # taught again
        self.assertIsNotNone(learned.lookup("open the wikipedia page for gold"))

    def test_teach_patterns(self):
        m = learned.TEACH.fullmatch("when I say focus mode, close Slack and open Paradev on the monitor")
        self.assertEqual((m.group(1), m.group(2)), ("focus mode", "close Slack and open Paradev on the monitor"))
        self.assertTrue(learned.LIST.fullmatch("what shortcuts do you know"))


class Routines(unittest.TestCase):
    def setUp(self):
        routines.FILE.unlink(missing_ok=True)

    def test_parse(self):
        r = routines.parse("every weekday at 9, open Slack and Paradev on the monitor")
        self.assertEqual((r["days"], r["time"], r["command"]), ([0, 1, 2, 3, 4], "09:00", "open Slack and Paradev on the monitor"))
        self.assertEqual(routines.parse("every day at 6:30 pm, pause the music")["time"], "18:30")
        self.assertEqual(routines.parse("every evening at 7 open spotify")["time"], "19:00")
        self.assertIsNone(routines.parse("open chrome at 9"))

    def test_due(self):
        routines.add(routines.parse("every weekday at 9, open Slack"))
        self.assertEqual(len(routines.due(datetime(2026, 12, 14, 9, 3))), 1)    # Monday, 3 min late
        self.assertEqual(len(routines.due(datetime(2026, 12, 14, 9, 4))), 0)    # already ran
        self.assertEqual(len(routines.due(datetime(2026, 12, 19, 9, 3))), 0)    # Saturday
        routines.add(routines.parse("every day at 8, open Chrome"))
        self.assertEqual(len(routines.due(datetime(2026, 12, 15, 8, 25))), 0)   # 25 min late: skipped


class Contacts(unittest.TestCase):
    def test_find(self):
        self.assertEqual(contacts.find("ritwik")["slack"], "U001")
        self.assertEqual(contacts.find("Gold Backend Devs channel")["slack"], "C001")
        self.assertIsNone(contacts.find("ramesh"))
        self.assertIsNone(contacts.find("gold backend dev that I", fuzzy=False))


if __name__ == "__main__":
    unittest.main()
