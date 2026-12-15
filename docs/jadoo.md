# Jadoo — "Hey Jadoo" voice control for the Mac

Say **"Jadoo, …"** and your Mac does it: open and arrange apps, type into the app you name, draft Slack messages, or hand anything else to a screen agent that can see and operate any app. It obeys only your voice once you've enrolled it, and asks before doing anything irreversible.

Design and the reasoning behind it: [jadoo-v2-design.md](jadoo-v2-design.md).

## What you can say

| Say | What happens | Tier |
|---|---|---|
| "Jadoo, Chrome" / "Jadoo, Chrome, monitor" / "…, laptop" | open / move the app's window (maximized above the Dock) | 0 |
| "Jadoo, Slack, full screen" / "…, maximize" / "…, close" / "…, hide" | resize / quit / hide | 0 |
| "Jadoo, Paradev on the monitor, Slack and Chrome on the laptop" / "Spotify on the left, Chrome on the right" / "Slack on the left of the monitor" | arranges several windows at once; two apps sent to one screen split left/right; halves and quarters use macOS's Window > Move & Resize | 0 |
| hold **⌃⌥Space** and speak (no "Jadoo" needed), let go | **push-to-talk**: sent the moment you release; for noisy rooms or meetings | — |
| "Jadoo, Paradev, type" / "Jadoo, Chrome, type" / just "Jadoo, type" | types into the named app; plain "type" = the window in front (chat apps excepted: then Paradev). Paradev: clicks into the agent prompt | 0 |
| while typing: "send" · "clear" · "stop" | Enter · empty the box · leave typing mode | 0 |
| "Jadoo, Slack, Jane, can you review my PR" / "Jadoo, tell Jane that …" | opens the DM by Slack ID and types a **draft**; "send" sends it | 0 |
| "Jadoo, Paradev, open settings" | anything else for a named app goes to Claude | 1 |
| "Jadoo, open the second result" / "reply to the last message saying …" | the screen agent reads the window and does it | 2 |
| "Jadoo, stop the music" / "pause" / "play" / "next" / "previous" / "louder" / "quieter" / "mute" | Spotify or Apple Music (whichever runs, or "Jadoo, Spotify, pause") and system volume, instantly | 0 |
| "Jadoo, stop" | stops the agent / typing if one is running; otherwise pauses the music | — |
| "Jadoo, when I say focus mode, close Slack and open Paradev on the monitor" | saves a **named shortcut**; "Jadoo, focus mode" runs all of it with no AI. "forget focus mode", "what shortcuts do you know" | learned |
| "Jadoo, every weekday at 9, open Slack and Paradev on the monitor" | a **routine**: runs by itself at that time, as if you said it (missed by ≤10 min while asleep: still runs). "what routines do I have", "delete the 9 o'clock routine" | routine |
| "Jadoo, **Gold CX**" | lists #gold-cx issues the owner hasn't replied to (headless Claude + the private `gold-cx` skill, ~45 s), opens a Cursor terminal + `claude "gold cx AS-…"` per issue that needs him; each session diagnoses with the wealth runbooks and saves a Slack **draft** | CX |
| "Jadoo, remember the wealth stage pipeline is <url>" · "what do you know about me" · "forget …" | personal facts Claude and the agent always see | facts |
| "Jadoo, **pager duty**" / "check the alerts" / "what paged" | finds wealth PagerDuty alerts (Slack alerts channel) he hasn't replied to via the private `pagerduty` skill, opens a Cursor + `claude "pagerduty PD-…"` session per alert (max 3) that investigates in depth (logs, metrics, GOMS/DB read-only, IST times) and saves a **draft** in the alert's thread | PD |
| "Jadoo, open the draft" / "the draft in Slack" | opens the latest Gold CX or PagerDuty draft | CX |
| "always listen" / "I'm going into a meeting" | ambient listening on/off: no "Jadoo" needed for your own voice (see 25 below) | mode |
| "open leave tracker on Slack and type a message" → dictate → "Jadoo, tag wealth and lending devs" → "Jadoo, fix the grammar" → "send" | compose a Slack message by voice; nothing is posted until "send" | Slack |
| "connect to <name>" / "connect Beekeeper <name>" | Beekeeper Studio connects to that saved connection: the name is matched (misheard too) against Beekeeper's own saved list, so renamed/new connections just work; disconnects from another one first, selects the row and presses Connect (same as a double-click). Private mishearings of names: `~/.jadoo/beekeeper.json` | apps |
| a saved-query shortcut (private, in `~/.jadoo/learned.json`) | `beekeeper_query`: connects, double-clicks the saved query in Saved Queries (a single click only selects it), presses the visible Run, waits for the status-bar run time to change, optionally drags the results' horizontal scrollbar to the far right. Runs only a single read-only SELECT, checked from Beekeeper's own copy of the query every time. **No tests for database flows** (owner's rule). | apps |
| "clipboard history" / "search clipboard for X" / "paste the second last copied item" | Raycast clipboard history (deeplink; Enter pastes into the app in front). Jadoo's own paste-typing marks its clipboard writes `org.nspasteboard.TransientType`/`ConcealedType`, so dictation never fills the history. One-time: in Raycast's "Request to run Clipboard History" dialog choose **Always Run Command** | clipboard |
| "check activity number 2" / "second activity" | reads item 2 of Slack's Activity list from its accessibility labels (instant, no agent), opens it in Slack, writes its text to `~/.jadoo/activity/item.json` and starts Claude in Cursor (wealth repo) with the private `slack-activity` skill: finds the real thread, links CX tickets (`AS-…`) with the #aspora-ogold-operations thread, drafts the CX update and/or a vendor follow-up (never sends); drafts land in `~/.jadoo/activity.json`, so "open the draft" types them | Slack |
| "Beekeeper disconnect" | Beekeeper Studio → File → Disconnect (saved shortcut) | apps |
| while typing (no "Jadoo" needed, the phrase must be ONLY the command): "clear" / "clear everything", "delete last word" / "delete last 3 words", "delete last line", "scratch that" (removes the last phrase Jadoo typed), "undo" / "redo", "new line" (Shift+Enter, never sends), "go to the end/start", "fix the grammar" | edits the draft by voice. Repeated words ("clear clear") are collapsed. Edits are trusted once the owner was verified in this typing session (one-word clips are too short to verify); "send" stays strict. Keys by hand: ⌥⌫ word, ⌘⌫ line, ⌘A ⌫ all, ⌘Z undo | typing |
| "Jadoo, restart" / "restart Jadoo" / "restart yourself" | Jadoo restarts itself (app + brain) from a detached shell; needs the name or "yourself", so dictating "restart" never restarts it | Jadoo |
| "continue typing" / "one more prompt" | dictate into the last prompt box again (after "send", typing already stays on; "stop" ends it) | typing |
| "Jadoo, issue 666" / "issue 12666" | opens that issue's thread, clicks into the reply box, types the saved draft if Slack's is missing; then "remove …" / "add …" edits it (screen agent, sending blocked) and "send" sends | CX |
| any command Claude worked out before (same or nearly the same words) | **replayed with no AI** (~0.5 s instead of ~3 s) | learned |
| when asked "… Confirm?": "confirm" / "no" | run / cancel the irreversible step | — |

**Context:** every command that reaches Claude (tier 1 or the agent) comes with (a) a compact snapshot of the screen — front app, window title, browser tab title + URL, main visible controls/text (~0.5 s, no screenshot) — and (b) a rolling **10-minute memory** of what was said and done in every tier (`~/.jadoo/recent.json`, survives restarts). So "search this on YouTube", "now do the same for platinum", "go back to the page before", "send that to Ritesh too" work. Agent tasks within 10 minutes continue the same Claude session.

**Follow-ups:** after a command works (or the screen agent finishes), Jadoo keeps listening for 20 s without "Jadoo" — "open Chrome and go to claude.ai" … "show me the usage". Each successful follow-up renews it; side talk gets no action from Claude and ends it. Follow-ups are voice-checked on their own audio (they never borrow the earlier "Jadoo" audio, so a colleague can't ride on the owner's voice).

"Jadoo" works anywhere in a sentence (what follows the last "Jadoo" is the command) and alone ("Jadoo" … pause … "Chrome, monitor"). Talking *about* Jadoo is ignored: Claude returns no action and it stays silent.

**Jadoo Island** (`listener/Island.swift`, SwiftUI): idle it is a black capsule the shape of the MacBook notch (invisible); when active it springs out of the notch on the screen you're using, with a living colour orb that reacts to the mic, a live waveform, a rotating gradient rim, the words, and the task list as capsules below. While the screen agent drives, a soft animated glow runs around the screen edge. Confirm card has Confirm / Cancel buttons. (It replaced an earlier bottom pill: dim dot when idle · **blue** + your live words while it hears you or waits for a follow-up · **purple** thinking · **orange** "Working: <task>" · **green** typing/draft · **yellow** "… Say confirm" · **teal** its spoken answer · grey "Not your voice".) Menu bar: 🎙 listening · ⌨️ typing · 🤖 agent · ❓ confirm · ⏺ recording · ⏸ paused.

**Tasks:** long jobs (screen agent, Gold CX, Cursor CX sessions) become numbered tasks shown in a list above the floating bar (⏳ running, ◌ queued, ❓ needs your OK, ✓ done with result, ✗ failed, for 90 s after finishing). You keep giving commands while they run; screen-agent tasks queue one at a time (two agents clicking would fight), background jobs run in parallel. "Jadoo, what are my tasks" speaks a summary, "Jadoo, cancel task 3" cancels one, "Jadoo, stop" stops the agent and its queue. `~/.jadoo/tasks.json` keeps the last 30.

**Talking back:** ask a question ("what's on my screen?", "what time is it in Dubai?") and it answers in 1–2 short sentences, spoken and shown in the bar. Its voice is **Kokoro-82M "af_heart"** (warm female, Apache-2.0 model via `kokoro-onnx`, fully local, ~1 s per sentence; `VOICE_NAME` in `actions.py`, alternatives af_bella / af_nicole / bf_emma) at 20% of the Mac's maximum (`VOICE_LEVEL`), whatever the system volume; macOS `say` is the fallback.

## How it works

```
mic ─► Jadoo.app (Swift, menu bar)                       brain (Python, started and supervised by Jadoo.app)
       Apple on-device speech recognition                 127.0.0.1:47823, token in ~/.jadoo/token
       cuts speech into phrases, keeps each   ── HTTP ─►  1. voice lock: is this the owner? (SpeechBrain ECAPA)
       phrase's audio (temp WAV) and sends                2. mode: command / typing / agent / confirming / enrolling
       only phrases with "Jadoo" (or all, in              3. tier 0 fastpath.py  – regex + contacts, ~0 s
       typing/confirm/enroll mode)                        4. tier 1 planner.py   – warm `claude -p`, fixed actions, ~1.5 s
                                                          5. tier 2 agent.py     – `claude -p` + cua-driver MCP, 5–60 s
                                                             guard.py (PreToolUse hook) blocks irreversible steps
                                                          actions.py executes (osascript / System Events, window-tools.js)
```

| File | Role |
|---|---|
| `jadoo/listener/main.swift` | menu-bar app: speech → phrases, wake-word pre-filter, audio WAVs, supervises the brain, polls its mode |
| `jadoo/brain/server.py` | the brain: modes, voice check, typing / Slack-draft / confirm logic, echo suppression |
| `jadoo/brain/fastpath.py` | tier 0: "<app>, <action>" grammar, app aliases (speech mishearings), Slack patterns |
| `jadoo/brain/planner.py` | tier 1: persistent `claude -p --input-format stream-json`, JSON-schema action plans |
| `jadoo/brain/agent.py` | tier 2: Claude Code session with only the safe cua-driver tools |
| `jadoo/brain/guard.py` | PreToolUse hook + shared rules: what counts as irreversible |
| `jadoo/brain/actions.py` | the whitelisted actions (open, move, type, menu, keys, Slack draft, …) + `screen_snapshot()` |
| `jadoo/brain/contacts.py` | `~/.jadoo/contacts.json` lookup (fuzzy, spoken aliases) |
| `jadoo/brain/voice_lock.py` | enrollment, calibration, verification |
| `jadoo/brain/routines.py` | routines: parse "every <day> at <time>, <command>", schedule, `~/.jadoo/routines.json` |
| `jadoo/brain/learned.py` | learned shortcuts: automatic (from successful Claude plans) and named ("when I say …"), `~/.jadoo/learned.json` |
| `setup/install-jadoo.sh` | venv + deps, builds Jadoo.app, LaunchAgent (starts at login) |

Private, never in the repo: `~/.jadoo/` holds the token, logs, contacts, voiceprint, model cache and the cached path to Paradev's prompt box.

## Why it's built this way (what was tried and what broke)

1. **Claude Code CLI, not the API.** No API key is needed: `claude -p` runs on the owner's Claude Code login. A fresh `claude -p` takes ~6 s, a *warm* one (`--input-format stream-json`, one process kept alive) ~1.5 s — and it remembers recent commands, so "move it back" works. `--tools ""` + `--json-schema` means tier 1 can only *choose* actions, never run anything itself.
2. **Tier 0 exists because voice needs speed.** Even warm Claude is 1.5 s; "open Chrome" via regex is 0.7 s end to end. The grammar "<app>, <action>" (Mohak's request) makes this reliable.
3. **Spoken replies were removed for success.** Jadoo's own "Moved Chrome to the laptop" was picked up by the mic as a new command. Now: a "pop" when it hears "Jadoo", silence on success, speech only to ask or report failure — plus `is_echo()` drops anything matching what Jadoo just said.
4. **Window actions name the app's process** (`window-tools.js --process`). "Open Cursor in the monitor" once moved Paradev, because Cursor hadn't opened and the script moved the front window. Jadoo also waits (≤15 s) for a just-launched app to have a window.
5. **Wake word anywhere**, after Mohak said "Jadoo" mid-sentence and it got typed instead of obeyed. Pause after "Jadoo" arms it for 6 s.
6. **Typing mode is fenced in**: it ends when you switch apps, after 2 min of silence, or on "send"/"stop"; Slack drafts accept only send/clear/stop so a side conversation is never typed into a colleague's DM. Bare "send"/"enter" works without "Jadoo" (people just say "send").
7. **Irreversible = confirm, in every tier.** The agent has `guard.py` as a Claude Code PreToolUse hook (it looks up the clicked element's label in the agent's own transcript); tiers 0/1 run the same rules (`plan_risk`). One confirmation token = one irreversible step. A first version let a tier-1 menu "Delete" through — that's why the check now lives in the brain too.
8. **The brain is a child of Jadoo.app**, so there is one app to start at login. macOS still checks Accessibility for the **Python** binary that runs `osascript` — enable "Python" in System Settings > Privacy & Security > Accessibility. Jadoo.app is signed with the machine's Apple Development identity when there is one, so rebuilds keep their permissions (ad-hoc signing made every rebuild a "new app").
9. **Dictation must be on** (System Settings > Keyboard): on-device recognition fails with "Siri and Dictation are disabled" otherwise.
10. **Context was missing**: each "Jadoo …" started nearly from scratch (only the tier-1 process remembered, until it restarted; fast-path and agent steps were invisible). Fix: the shared 10-minute memory + screen snapshot above. Measured: the planner is *faster* with them (~1.2 s, answers directly) than without (it had to escalate "search this on YouTube" to the slow agent).
11. **Electron apps hide their content** from accessibility clients until asked: Jadoo.app sets `AXManualAccessibility` on every app as it comes to the front. CEF apps (Spotify) still expose almost nothing — the snapshot then has only the window title, and the agent uses screenshots.
12. **Dictation that mentions "Jadoo"** used to be dropped (treated as a command that meant nothing); now it's typed.
13. **Music drowned out commands**: with a song playing, "stop the music" was transcribed mixed with lyrics. Like Siri, Jadoo now ducks the volume to ~1/5 the moment it hears "Jadoo" and restores it when the phrase ends (before the command runs, so "louder" still works); media commands are tier 0 (~0.8 s). Spotify Free ignores play/skip while an ad plays.
14. **Learned shortcuts** (idea from [Atticus](https://github.com/SaarthurR/atticus-mac), MIT): a successful tier-1 plan is stored and replayed with no AI next time (3.2 s → 0.5 s). Never learned: commands with context words ("this", "it", "same", "again", "back"…, whose meaning depends on the screen or the last step) and plans with one-off content (messages, typed text, agent tasks). Two bugs found while testing: Jadoo's spoken "Saved. Say gold research" made the echo filter swallow the owner's next "gold research" (now it says only "Saved", and an echo must repeat nearly all of what Jadoo said); and a forgotten shortcut got re-learned when Claude re-planned it from the 10-minute memory (now forgotten names are blocked from auto-learning, and the memory records the forget).
15. **Gold CX** is owner-specific: the `gold-cx` skill lives in `~/.claude/skills/gold-cx/` (it holds company channel/user IDs, so it is not in this public repo). Two traps: `claude --allowedTools "a,b" "prompt"` reads the prompt as another tool (needs `--` before it), and Slack allows one attached draft per channel, so the skill also stores each draft in `~/.jadoo/gold-cx.json` for Jadoo to type in. Cursor "wouldn't open" earlier only because the brain had inherited `ELECTRON_RUN_AS_NODE=1` from a Paradev terminal; the brain now strips it.
16. **Enrollment outliers**: the first real enrollment caught a 0.8 s stray sound as sample 1 (similarity 0.07 to the other nine, which scored 0.67–0.92). It dragged the threshold to the 0.30 floor. Enrollment now drops samples that match the rest below 0.4 (keeping at least five). Result: 9 samples, threshold 0.50, the owner 0.75–0.93, three other voices 0.06–0.15.
17. **The voice lock rejected its owner** (27 of 40 commands in the first 10 minutes). Cause: people say "Jadoo" … pause … "Chrome laptop", so the check ran on the second phrase alone, often < 0.6 s ("Slack", "send") — too short to judge, or scoring 0.03–0.25, overlapping other voices (≤ 0.21). Fixes: (a) score only voiced audio (pauses removed); (b) threshold calibrated on 0.8 s clips (0.34); (c) the listener joins the bare "Jadoo" audio to the command it armed, so the check sees 2–3 s; (d) after a clear match, too-short follow-ups are trusted for 60 s (judgeable mismatches are still refused); (e) confident matches (≥ 0.5) adapt the voiceprint (rolling 30) so it learns how the owner sounds giving commands. Rejected phrases (last 20) are kept in `~/.jadoo/voice/rejected/` for tuning.
18. **A restart in the middle of dictation lost the rest of it** (the brain was restarted to apply a fix while the owner was dictating). The brain now saves its mode to `~/.jadoo/state.json` and restores typing/drafting after a restart; restarts should also wait until Jadoo is idle (mode `command`, listener quiet).
19. **Speed (compared with Atticus)**: Atticus uses the same `claude -p` stream-json pattern, but defaults to Haiku and does its hands in-process. Measuring Jadoo showed the model isn't the bottleneck (warm plan 1.0–1.3 s on Opus, Sonnet and Haiku alike) — the hands were: every action spawned osascript several times (~0.15 s each), the app→process lookup walked every process (1.2 s, on every command), `mac_context` ran per command (0.35 s) and the Paradev prompt was found by walking the AX tree (2–4 s). Fixes: cached process names (`whose` lookup, 0.14 s once), one combined front/window check, skip `open`/waits when the app is already in front, context reused for 4 s, prompt found with a cua-driver query (~0.9 s). Instant commands: median 2.7 s → 0.5–1.0 s; "Paradev, type" 4 s → 1 s.
20. **Sentences split by a pause** ("tell me what is" … "Cursor terminal") were acted on half at a time: the second half alone became ⌃\` and closed the terminal. A phrase that means nothing is now kept for 10 s (timed from when it was said) and joined to the next phrase. The planner is told that reading a terminal is a question (look, don't toggle panels), and the agent ends information tasks with `ANSWER:` which Jadoo speaks.
21. **Missing knowledge** ("open the wealth stage pipeline" — where is it?): "Jadoo, remember …" stores facts in `~/.jadoo/knowledge.md`, given to Claude and the agent with every command. "what do you know about me", "forget …".
22. **Too many confirmations** while editing a CX draft: the guard treated any label containing "reply" as risky, so clicking INTO Slack's "Reply to thread…" box needed a confirm on every edit; Enter to pick an @-mention counted as "send"; one confirm covered one step, so "send the draft" (focus + Send) needed two; and the owner's "confirm" said over Jadoo's long spoken question was dropped as echo. Now: only buttons/links/menu items can be irreversible, the agent clicks mention suggestions, a confirm covers the approved step + one follow-up within 90 s, the spoken question is short (details in the bar), and an answer heard over Jadoo's own voice counts when it has more confirm/no words than Jadoo said.
23. **Confirm only for crucial things** (owner's rule): sending/posting a message, deleting (not text in an Edit menu), money (pay, buy, checkout, transfer), merge, deploy, Enter/⌘Enter that sends in a chat app, moving files to the Trash. Editing a draft, archiving, approving, discarding, leaving etc. never ask.
24. **Granola can't type into other apps** (it only transcribes meetings), so typing uses Apple speech + paste.
25. **Saying "Jadoo" all day is awkward in an office.** Ambient listening (on by default, needs a voiceprint): a phrase without "Jadoo" is acted on only if (a) the owner's voice is clearly verified (no short-phrase trust; other voices are never saved), (b) no call is on (Zoom `CptHost`, FaceTime, a Meet/Teams/huddle window in front), and (c) it is a fast-path command / learned shortcut, or Claude, told it was NOT addressed, judges it unmistakably meant for the assistant (≥3 words). Remember/teach/routine phrases still need "Jadoo"; ambient phrases are never learned, never shown on the island until acted on, and never logged. "always listen" / "I'm going into a meeting" / "only when I call you" toggle it.
26. **A dictated sentence that mentioned Jadoo became a command** ("…right now I have to say Jadoo Paradev" opened Paradev, ended typing, lost the sentence and the next three). While typing, "Jadoo" counts only at the START of a phrase. After "send" in a prompt box, typing mode stays on so the next thing said is the next prompt (Slack drafts still end on send); "continue typing" / "one more prompt" goes back to the last prompt box. Typing idles out after 5 min, a dictation phrase ends after 1.3 s of quiet (0.8 s for commands), continuation phrases are typed in lower case, and "Paradev bhej do" / "bhej do" send.

27. **Repeated commands (14 Dec log review).** Each repeat had a cause: a *minimised* Chrome was "moved to the monitor" three times while staying invisible (window-tools now un-minimises first); "make it smaller" went to the screen agent (10–16 s) so it was asked again and two agents fought (now `window_size center`, instant); "close this bill" quit an unrelated app named like the misheard word (quit only a clearly named app); complaints like "I can't see Chrome" and "permission granted" were learned as shortcuts (never now); "Restart Jadoo" while dictating dropped typing mode (Jadoo must lead; a bare Jadoo keeps typing). The planner is told a repeated request means it didn't work: do it differently, never a second identical agent task.
28. **Jadoo heard itself.** The brain already ignored its own reply, but the listener showed it on the island and opened a follow-up, so it looked like input. Jadoo now writes `~/.jadoo/speaking` (until when it is talking) and the listener drops any phrase that started in that window (except while confirming, where the brain separates an answer from echo).

29. **A Slack leave message took 11 agent tasks and came out with the cc line twice.** "Open leave tracker on Slack and type a message" went to the screen agent, then every dictated sentence became its own 7–16 s agent task; the agent asked to confirm Shift+Enter (a new line) and Enter to pick an @-suggestion; queued tasks each added the cc line. Now: `slack_message` with no text opens the channel (Slack's ⌘K switcher when it isn't a contact) and dictation types each phrase straight into the box; "Jadoo, tag wealth and lending devs" inserts a real mention (types @handle, picks with Tab, never Enter); "Jadoo, fix the grammar / reframe" rewrites the draft with Claude (~2.5 s), keeping cc lines as real mentions; "send" posts and ends. Shift+Enter is never risky, the agent picks suggestions with Tab, blocked steps are logged to `~/.jadoo/guard.log`, and the confirm question says what the step is ("Should I press Enter in Slack? Say confirm").

30. **"Delete last line" answered "I don't have that shortcut".** A typed reply via the planner dropped Slack draft mode, so the phrase reached the shortcut-forget rule (`delete|remove <name>`). Now: forgetting needs "forget" or the word "shortcut"; an editing phrase outside typing mode edits the focused box (with "Jadoo", or 3+ words when ambient); typing/pressing keys into the draft keeps draft mode; "open chat with X" only opens the chat (dictation starts only when asked to type/message), never ⌘K + name + Enter.

31. **"New line" did nothing.** Apple's recogniser turns the spoken words into a real line break (`heard: \n`), and a pasted line break is ignored by Slack. Line breaks (alone or mid-sentence) are now pressed as Shift+Enter; a lone "," / "." attaches to the previous word; leading "can you / now / just / ok" no longer stop an edit command from matching.

32. **Speech recognition was the root of most failures** (Grahana, Bheegi Par, "I miss you", Ritwik, Akasa, lending debts…). Measured, not guessed: `jadoo asr record` records the owner reading 40 private sentences through the real listener (each saved with Apple's live text), `asr/bench.py` scores candidates. Results (WER / key terms / delay): Apple live 17.5% / 13/36; Apple SpeechAnalyzer (macOS 26) 17.8% / 19/36 / 0.09 s; Parakeet TDT v2 26% (84% on Hinglish) / 0.11 s; Whisper large-v3-turbo 63% (writes Hindi in Devanagari, translates); Whisper + vocabulary hint 18.5% / 27/36 / 0.39 s; **hybrid 10.3% / 28/36**. Live since 14 Dec (`asr_second_pass.py`): Apple still does wake word + end of phrase; the finished phrase is re-transcribed by Whisper (warm in the brain, hint = private terms + contact first names + apps) and `asr_hybrid.choose` keeps Apple's text for Hinglish (Devanagari output or ≥2 Hindi words) and strips a wake word Apple didn't hear. Over 1.5 s or any error: Apple's text. Both transcripts of addressed phrases go to `~/.jadoo/asr/live.jsonl` (local); ambient phrases are refined but never logged. `JADOO_ASR=apple` turns it off. A recording artefact found on the way: the island cut long sentences at its line edge (now wraps).

33. **Opened apps stayed behind other windows.** Jadoo is a background menu-bar app, and recent macOS often launches an app it `open`s behind the current window; Jadoo then waited 3 s and said "opened" anyway. Now `_bring_front` activates the app, unhides it, un-minimises its windows, sets its process frontmost and raises its window, repeated every 0.8 s while the app is still starting; links opened in a named browser and Slack chats get the same push. `open_app` reports honestly when another app stayed in front. Measured: running-but-behind app in front in 0.7 s; cold start 2.3 s.

34. **Slack, a day of logs (14 Dec).** Why Slack requests failed: (a) one unanswered confirm (task 82, 10:24) kept the screen-agent queue blocked until 16:33 — every later task (Activity, Chetan's message…) sat "queued behind task 82", and cancelling it didn't start the next one; (b) Jadoo's own check still treated Shift+Enter as a send; (c) the owner's short "confirm"/"send" scored 0.24–0.32 (< 0.337) and were refused; (d) Activity, edit message, strikethrough… went to the screen agent (7–28 s each, duplicates); (e) after "edit that message" each dictated phrase went through Claude (~6 s, words lost); (f) with a ready draft open, everything else said was silently dropped; (g) occasional Automation -1743 errors. Fixes: a waiting task that times out / is declined / cancelled frees the queue, plus a watchdog; Shift+Enter never risky; control words ≥ 0.2 trusted right after the owner was verified; `slack_do` uses Slack's own shortcuts (verified in its menus: Activity ⌘⇧M, Unreads ⌘⇧A, Threads ⌘⇧T, Back ⌘[, Forward ⌘]; Drafts & sent / Later via the Go menu; mark all read ⇧Esc; edit last ↑; formatting ⌘⇧X/⌘B/⌘I/⌘⇧C…) and the planner must use it before agent_task; edit_last enters typing mode ("save" saves); "strike/bold the first/last line"; a ready draft passes other speech to the planner (ambient rules) and comes back after; -1743 is retried once.

35. **Finished Activity sessions stayed "running" on the island for days** (tasks 90, 93, 95): Gold CX sessions are closed when their draft appears, Activity sessions had no such signal. Now they finish when `~/.jadoo/activity.json` is saved after they started, and any Claude-in-Cursor session leaves the island after 45 min. "Jadoo, clear tasks" clears the list (a screen-agent task that is really working stays); "Jadoo, move yourself to the bottom / top" moves the island (bottom: above the Dock, tasks above it, nothing shown while idle).

## Permissions

Jadoo: Microphone, Speech Recognition, Accessibility. Python (the brain): Accessibility, Automation → System Events. cua-driver (agent): Accessibility, Screen Recording. Dictation on.

## Testing

`./setup/test-jadoo.sh` — unit tests for wake word, fast path (every phrasing), contacts, guard (both transcript escapings), tier-1 confirmation rules, echo filter, learned shortcuts and routines. No GUI, private state redirected to a temp folder. Run before every commit; add a case for every bug fixed.

```bash
jadoo/bin/jadoo "chrome monitor"                     # through the running brain, as if spoken
jadoo/bin/jadoo --dry-run "open paradev settings"    # plan only
curl -s -X POST -H "X-Jadoo-Token: $(cat ~/.jadoo/token)" -d '{"text":"Jadoo, TextEdit, type","source":"voice"}' \
     http://127.0.0.1:47823/utterance                # exactly what the listener sends
tail -f ~/.jadoo/jadoo.log ~/.jadoo/listener.log
```

Test anything that sends or deletes in your **own** Slack DM or a scratch TextEdit document, and read the result back from the app (`cua-driver call get_window_state … query`), not from Jadoo's log. Guard unit tests: feed `guard.py` JSON tool calls on stdin (exit 2 = blocked).

## Limits

- Voice lock is a convenience lock against people nearby, not high security (a recording of your voice passes).
- Speech is English (India) on-device; change `Locale(identifier:)` in `main.swift` for another accent.
- The agent costs Claude Code usage and takes 5–60 s; simple commands never reach it.
- One external monitor; "monitor" = first non-built-in display.

## Open items (as of 2026-12-14)
- ~~Voice~~ done: Kokoro af_heart (`kokoro` itself fails to build on Python 3.13 because of spaCy; `kokoro-onnx` works).
- ~~Jadoo Island~~ done (`Island.swift`).
- Agent speed: the agent now uses Sonnet (`JADOO_AGENT_MODEL`, measured 19.3 s vs 30.8 s on Opus for the same 11-step task) and reads windows as text. Next: fewer steps per browser task (they need prepare/read/click setup), streaming partial output.
- **Second voice recording** ("jadoo enroll more") optional now that adaptation lifted the owner's scores to ~0.7–0.8.
