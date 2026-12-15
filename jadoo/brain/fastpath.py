"""Instant handling for the most common commands, without asking Claude.

Claude takes ~1.5 s even when warm; these patterns cover most everyday commands and run in
milliseconds. Anything that doesn't match cleanly (or names an app we can't resolve) returns
None and goes to Claude as usual, so the fast path can never do something Claude wouldn't.
"""

from __future__ import annotations

import difflib
import re

# Spoken names -> app names (speech recognition spellings included).
ALIASES = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "crome": "Google Chrome", "krome": "Google Chrome",
    "paradev": "Paradev", "para dev": "Paradev", "paradav": "Paradev", "paradave": "Paradev", "para dave": "Paradev",
    "parade": "Paradev", "para": "Paradev", "paradise": "Paradev", "parody": "Paradev", "paradox": "Paradev", "parra": "Paradev", "superset": "Paradev",
    "beekeeper": "Beekeeper Studio", "bee keeper": "Beekeeper Studio", "beekeeper studio": "Beekeeper Studio",
    "biggie": "Beekeeper Studio", "bheegi": "Beekeeper Studio", "bigi": "Beekeeper Studio", "be keeper": "Beekeeper Studio",
    "slack": "Slack", "cursor": "Cursor", "cursive": "Cursor", "curser": "Cursor", "kursor": "Cursor",
    "kar": "Cursor", "car sir": "Cursor", "cursor app": "Cursor", "finder": "Finder", "terminal": "Terminal", "notes": "Notes",
    "safari": "Safari", "mail": "Mail", "calendar": "Calendar", "spotify": "Spotify", "whatsapp": "WhatsApp",
    "system settings": "System Settings", "settings app": "System Settings", "textedit": "TextEdit",
    "text edit": "TextEdit", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
    "raycast": "Raycast", "zoom": "zoom.us", "granola": "Granola", "notion": "Notion",
}

TARGET = {"laptop": "laptop", "macbook": "laptop", "mac": "laptop", "laptop screen": "laptop",
          "monitor": "monitor", "screen": "monitor", "external monitor": "monitor", "big screen": "monitor",
          "display": "monitor", "external display": "monitor"}

FILLER = r"(?:please\s+|can you\s+|could you\s+|just\s+)?"
THE = r"(?:the\s+|my\s+)?"


def resolve_app(spoken: str, running: list[str]) -> str | None:
    s = spoken.lower().strip(" .,!?")
    s = re.sub(r"\b(app|application|window)\b", "", s).strip()
    if not s or s in ("it", "this", "that"):
        return None
    if s in ALIASES:
        return ALIASES[s]
    by_lower = {a.lower(): a for a in running}
    if s in by_lower:
        return by_lower[s]
    close = difflib.get_close_matches(s, list(by_lower) + list(ALIASES), n=1, cutoff=0.8)
    if close:
        return by_lower.get(close[0]) or ALIASES.get(close[0])
    return None


def split_app(command: str, running: list[str]) -> tuple[str | None, str]:
    """The main grammar is "<app>, <action>" ("Paradev, type", "Chrome, move to monitor").
    Returns (app, action words) when the command starts with an app name, else (None, command)."""
    words = re.sub(r"[,.!?]", " ", command.lower()).split()
    if words and words[0] == "please":
        words = words[1:]
    for n in (3, 2, 1):  # longest app name first ("google chrome", "system settings")
        if len(words) >= n:
            name = " ".join(words[:n])
            exact = name in ALIASES or name in {a.lower() for a in running}
            app = resolve_app(name, running) if exact or n == 1 else None
            if app:
                return app, " ".join(words[n:])
    return None, command


def app_first_plan(app: str, rest: str) -> list[dict] | None:
    """Action words that follow an app name. None = let Claude handle it (with the app given)."""
    r = re.sub(r"^(?:please|can you|just)\s+", "", rest.strip())
    r = re.sub(r"\s+please$", "", r)
    if r in ("", "open", "launch", "start", "show", "switch", "go", "focus", "bring up", "open it"):
        return [{"action": "open_app", "app": app}]
    if re.fullmatch(r"(?:start\s+)?(?:type|typing|dictate|dictation|write|prompt|ask|give (?:a |the )?prompt)", r):
        return [{"action": "start_typing", "app": app}]
    m = re.fullmatch(r"(?:(?:move|go|take|send|put|shift|bring)\s+)?(?:it\s+)?(?:back\s+)?(?:to|on|onto|in)?\s*" + THE
                     + r"(laptop screen|external monitor|external display|big screen|laptop|macbook|monitor|screen|display)", r)
    if m:
        return [{"action": "open_app", "app": app}, {"action": "move_window", "target": TARGET[m.group(1)], "app": app}]
    if re.fullmatch(r"(?:make (?:it )?)?full ?screen", r):
        return [{"action": "window_size", "mode": "full_screen", "app": app}]
    if re.fullmatch(r"(?:make (?:it )?)?(?:maximi[sz]e(?:d)?|max|fill(?: the)? screen|fill|big)", r):
        return [{"action": "window_size", "mode": "maximize", "app": app}]
    if re.fullmatch(r"(?:make (?:it )?)?(?:smaller|small|normal(?: size)?|cent(?:er|re)(?:d| it)?|smaller (?:and )?cent(?:er|re))", r):
        return [{"action": "window_size", "mode": "center", "app": app}]
    if r in ("close", "quit", "exit", "kill", "close it", "quit it"):
        return [{"action": "quit_app", "app": app}]
    if r in ("hide", "minimise", "minimize", "hide it"):
        return [{"action": "hide_app", "app": app}]
    if r in ("send", "send it", "enter", "submit"):
        return [{"action": "press_keys", "keys": "return", "app": app}]
    return None


def slack_plan(command: str) -> list[dict] | None:
    """"message rutvik can you check the logs", "tell dhwaj that …", "slack shabbir …",
    "send a message to gold backend dev saying …". Only when the name is a known contact.
    Keeps the original capitalisation of the message text."""
    import contacts
    c = command.strip(" .!?")
    # "open chat with Ritwik" / "chat with Ritwik": just open the conversation (never ⌘K + Enter)
    m = re.fullmatch(r"(?:open\s+)?(?:the\s+|a\s+|my\s+)?(?:slack\s+)?(?:chat|dm|conversation)\s+(?:with\s+)?(.+?)"
                     r"(?:\s+(?:on|in)\s+slack)?", c, re.I)
    if m:
        who = contacts.find(m.group(1))
        if who:
            return [{"action": "slack_message", "to": who["name"], "text": ""}]
    m = re.fullmatch(r"(?:send\s+)?(?:a\s+)?(?:slack\s+)?(?:message|msg|ping|text|slack|tell|ask|dm)\s+(?:to\s+)?(.+)",
                     c, re.I)
    if not m:
        return None
    words = m.group(1).replace(",", " ").replace(":", " ").split()
    # exact names first, longest first ("gold backend dev …"); fuzzy only for short names, so a
    # fuzzy match can never swallow the start of the message ("gold backend dev that I …")
    tries = [(n, False) for n in range(min(5, len(words) - 1), 0, -1)] + \
            [(n, True) for n in range(min(2, len(words) - 1), 0, -1)]
    for n, fuzzy in tries:
        who = contacts.find(" ".join(words[:n]), fuzzy=fuzzy)
        if who:
            text = re.sub(r"^(?:saying|that|to say|asking|and say)\s+", "", " ".join(words[n:]), flags=re.I).strip()
            return [{"action": "slack_message", "to": who["name"], "text": text}] if text else None
    return None


MEDIA = [  # (pattern, command): whole phrase after "Jadoo" (and after an optional "Spotify,"/"music,")
    (r"(?:stop|pause|halt)(?: (?:the |this )?(?:music|song|songs|playback|spotify|track|it))?", "pause"),
    # a bare "start"/"continue" is too common to mean music (16:50 on 14 Dec: "Start" started Spotify)
    (r"(?:play|resume)(?: (?:the |some )?(?:music|song|songs|playback|spotify|it))?|(?:continue|start) (?:the |some )?(?:music|song|songs|playback|spotify)", "play"),
    (r"(?:next|skip)(?: (?:the )?(?:song|track|one))?|play (?:the )?next(?: song| track)?", "next"),
    (r"(?:previous|last|go back)(?: (?:the )?(?:song|track|one))?|play (?:the )?previous(?: song| track)?", "previous"),
    (r"(?:volume up|louder|increase (?:the )?volume|turn (?:it )?up)", "volume_up"),
    (r"(?:volume down|quieter|softer|lower (?:the )?volume|decrease (?:the )?volume|turn (?:it )?down)", "volume_down"),
    (r"mute(?: it| the (?:sound|music|volume))?", "mute"),
    (r"unmute(?: it)?", "unmute"),
]


def media_plan(c: str) -> list[dict] | None:
    app = None
    m = re.match(r"(spotify|music|apple music)[,\s]+(.+)", c)
    if m:
        app, c = ("Spotify" if m.group(1) == "spotify" else "Music"), m.group(2)
    for pattern, command in MEDIA:
        if re.fullmatch(pattern, c):
            return [{"action": "media", "command": command, **({"app": app} if app else {})}]
    return None


POSITION = {"left": "left", "left side": "left", "right": "right", "right side": "right", "top": "top",
            "bottom": "bottom", "full screen": "full_screen", "fullscreen": "full_screen"}


def arrange_plan(c: str, running: list[str]) -> list[dict] | None:
    """"paradev on the monitor, slack and chrome on the laptop", "spotify on the left, chrome on the right",
    "slack on the left of the monitor". Two or more apps sent to the same screen without a position
    are split left/right automatically. Any app it can't resolve -> None (Claude handles it)."""
    clauses = [x.strip() for x in re.split(r",|;|\s+and then\s+|\s+then\s+", c) if x.strip()]
    screens = "laptop screen|external monitor|external display|big screen|laptop|macbook|monitor|screen|display"
    positions = "left side|right side|left|right|top|bottom|full ?screen"
    placed = []  # (app, screen or None, position or None)
    for clause in clauses:
        m = re.fullmatch(r"(?:put |move |place )?(.+?)\s+(?:on|to|in|at)\s+(?:the |my )?"
                         rf"(?:({positions})(?:\s+(?:of|on)\s+(?:the |my )?({screens}))?|({screens}))", clause)
        if not m:
            return None
        names = [n for n in re.split(r"\s*(?:,|\band\b|&)\s*", m.group(1)) if n]
        apps = [resolve_app(n, running) for n in names]
        if not apps or None in apps:
            return None
        pos = POSITION.get((m.group(2) or "").replace("  ", " ")) if m.group(2) else None
        screen = TARGET.get(m.group(3) or m.group(4) or "")
        for a in apps:
            placed.append([a, screen, pos])
    if len(placed) < 2 and not any(p[2] for p in placed):
        return None  # a single "X on the monitor" is the normal move rule
    for screen in {p[1] for p in placed if p[1]}:  # auto-split apps sharing a screen with no position
        same = [p for p in placed if p[1] == screen and not p[2]]
        if len(same) == 2:
            same[0][2], same[1][2] = "left", "right"
    plan = []
    for app, screen, pos in placed:
        plan.append({"action": "open_app", "app": app})
        if screen:
            plan.append({"action": "move_window", "target": screen, "app": app})
        if pos:
            plan.append({"action": "window_size", "mode": pos, "app": app})
    return plan


CHAT_APPS = {"Slack", "WhatsApp", "Messages", "Mail", "Microsoft Teams", "Discord", "Telegram", "Microsoft Outlook"}


def typing_target(context: dict) -> str:
    """"type" with no app: the window in front (Chrome, Paradev, Cursor…), except chat apps — a stray
    "type" must never start dictating into someone's DM — where it falls back to Paradev."""
    front = (context or {}).get("frontmost_app") or ""
    return "Paradev" if not front or front in CHAT_APPS or front in ("Superset", "Jadoo") else front


def fast_plan(command: str, context: dict) -> list[dict] | None:
    c = command.lower().strip(" .,!?")
    c = re.sub(r"[,\s]+please$", "", re.sub(r"^please[,\s]+", "", c))
    running = context.get("running_apps", [])

    # Task tracker: "what are my tasks", "task status", "cancel task 3"
    if re.fullmatch(r"(?:what(?:'s| is| are)? (?:my |the )?(?:tasks?|running|in progress|going on)(?: status)?|"
                    r"(?:tasks?|task status|status of (?:my |the )?tasks?|show (?:my )?tasks?|what(?:'s|s| is) running)"
                    r"|how are my tasks(?: going)?)", c):
        return [{"action": "tasks_status"}]
    m = re.fullmatch(r"(?:cancel|stop|kill) task(?: number)? (\d+)", c)
    if m:
        return [{"action": "cancel_task", "id": m.group(1)}]

    # "open the draft", "the draft in slack", "show me my draft" -> latest Gold CX draft
    if re.fullmatch(r"(?:open |show |show me |go to |take me to )?(?:the |my )?(?:latest |last |cx |gold cx )?draft"
                    r"(?: reply)?(?: in slack| on slack)?", c):
        return [{"action": "cx_issue", "issue": "latest"}]

    # Ambient listening on/off ("always listen" / "only when I call you", "I'm in a meeting")
    if re.fullmatch(r"(?:(?:always|keep|just) listen(?:ing)?(?: to me)?(?: always)?|listen (?:to me )?always|stay on|always on"
                    r"|no (?:need for |more )?wake word|(?:i'?m|i am) (?:back|free)(?: now)?)", c):
        return [{"action": "listen_mode", "on": True}]
    if re.fullmatch(r"(?:only (?:listen |respond |reply )?when i (?:call|say) (?:you|your name|jadoo)|wake word(?: only| mode)?"
                    r"|stop (?:always )?listening(?: to everything)?|(?:i'?m|i am) (?:in|going into|joining) (?:a |the )?(?:meeting|call)"
                    r"|meeting mode)", c):
        return [{"action": "listen_mode", "on": False}]

    # Beekeeper: "connect to <name>" / "connect Beekeeper <name>" (names from Beekeeper's saved list)
    m = re.fullmatch(r"(?:connect|connect to|connect (?:beekeeper|bee keeper|biggie|bheegi)(?: to)?|(?:beekeeper|biggie|bheegi) connect(?: to)?"
                     r"|open (?:the )?connection)\s+(.+?)(?: (?:in|on) (?:beekeeper|biggie|bheegi))?", c)
    if m:
        import beekeeper
        name = beekeeper.match(m.group(1))
        if name:
            return [{"action": "beekeeper_connect", "name": name}]

    # clipboard history (Raycast): "clipboard history", "paste the second last copied item", "search clipboard for X"
    if re.fullmatch(r"(?:show |open )?(?:my )?(?:clipboard|clipboard history|copy history|copied items|my copies)", c):
        return [{"action": "clipboard_history"}]
    m = re.fullmatch(r"(?:search|find) (?:the |my )?(?:clipboard|copy history|clipboard history) for (.+)", c)
    if m:
        return [{"action": "clipboard_history", "search": m.group(1)}]
    ORD = {"last": 1, "latest": 1, "previous": 2, "second": 2, "2nd": 2, "second last": 2, "third": 3, "3rd": 3,
           "third last": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5}
    m = re.fullmatch(r"paste (?:the |my )?(last|latest|previous|second last|third last|second|2nd|third|3rd|fourth|4th|fifth|5th)"
                     r"(?: one)? (?:copied |copy |clipboard )?(?:item|thing|copy|text|one)?", c)
    if m:
        return [{"action": "clipboard_paste", "n": ORD[m.group(1)]}]

    # daily standup to my own Slack DM ("every day at 11:45, send my standup to Slack")
    m = re.fullmatch(r"(?:every ?day|daily|each day|every weekday) (?:at )?(\d{1,2}(?:[:. ]\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?)[, ]*"
                     r"(?:send |post )?(?:me )?(?:my |the )?stand ?up(?: update)?(?: (?:to|on|in) (?:my )?(?:slack|dm|personal slack))?", c)
    if m:
        when = re.sub(r"\s*([ap])\.?m\.?$", r"\1m", m.group(1).strip())  # "11.45 a.m." -> "11.45am"
        when = re.sub(r"[. ](\d{2})", r":\1", when)                    # "11.45" / "11 45" -> "11:45"
        return [{"action": "schedule_standup", "time_": when}]
    if re.fullmatch(r"(?:stop|cancel|remove|delete) (?:the |my )?(?:daily )?stand ?up(?: routine)?", c):
        return [{"action": "schedule_standup", "off": True}]
    if re.fullmatch(r"(?:send|post|give)(?: me)? (?:my |the )?stand ?up(?: update)?(?: (?:to|on|in) (?:my )?(?:slack|dm))?(?: now)?|stand ?up to slack", c):
        return [{"action": "standup_now"}]

    # the floating island: clear its task list, move it out of the way
    if re.fullmatch(r"(?:clear|hide|dismiss|remove|close)(?: all| the| my)* (?:tasks?|task list|activities|activity list|list)", c):
        return [{"action": "dismiss_tasks"}]
    m = re.fullmatch(r"(?:(?:move|put|take|shift) (?:yourself|jadoo|the island|island|you)|go) (?:to )?(?:the )?(bottom|top|down|up)(?: of the screen)?", c)
    if m:
        return [{"action": "island_position", "where": "bottom" if m.group(1) in ("bottom", "down") else "top"}]

    # Slack Activity item N -> Claude ("check activity number 2", "second activity", "activity 3")
    ORDN = {"first": 1, "1st": 1, "one": 1, "second": 2, "2nd": 2, "two": 2, "to": 2, "third": 3, "3rd": 3, "three": 3,
            "fourth": 4, "4th": 4, "four": 4, "for": 4, "fifth": 5, "5th": 5, "five": 5, "sixth": 6, "six": 6}
    m = (re.fullmatch(r"(?:please )?(?:check|open|handle|take|look at|see|pick|work on)?(?: the| this)? ?(?:slack )?activit(?:y|ies)"
                      r"(?: (?:number|no\.?|item|#))? (\w+)(?: (?:on|in) slack)?", c)
         or re.fullmatch(r"(?:please )?(?:check|open|handle|take|look at|see|pick|work on)?(?: the)? ?(\w+) activity(?: item)?(?: (?:on|in) slack)?", c))
    if m:
        k = m.group(1)
        n = int(k) if k.isdigit() else ORDN.get(k)
        if n:
            return [{"action": "slack_activity", "n": n}]

    # Slack by shortcut
    SLACK_OPS = [(r"(?:show|open|go to|check)(?: me)?(?: the| my)? (?:slack )?activit(?:y|ies)(?: (?:tab|dab))?(?: (?:on|in) slack)?|activity (?:tab|dab)(?: on slack)?", "activity"),
                 (r"(?:show|open|go to)(?: me)?(?: the| my)? (?:slack )?unreads?(?: (?:on|in) slack)?", "unreads"),
                 (r"(?:show|open|go to)(?: me)?(?: the| my)? (?:slack )?threads(?: (?:on|in) slack)?", "threads"),
                 (r"(?:show|open|go to)(?: me)?(?: the| my)? (?:slack )?drafts?(?: (?:and|&) sent)?(?: (?:on|in) slack)?", "drafts"),
                 (r"mark (?:everything|all(?: messages)?|it all) (?:as )?(?:read|red)(?: (?:on|in) slack)?", "mark_all_read"),
                 (r"edit (?:my |the |that )?(?:last )?message(?: (?:on|in) slack)?|edit that", "edit_last")]
    for pat, op in SLACK_OPS:
        if re.fullmatch(pat, c):
            return [{"action": "slack_do", "op": op}]

    # in a message box: real @-mentions and grammar fixes
    m = re.fullmatch(r"(?:and )?(?:cc (?:and )?)?(?:tag|mention)\s+(.+)", c)
    if m:
        return [{"action": "slack_mention", "name": m.group(1)}]
    if re.fullmatch(r"(?:fix|correct|check)(?: the| my)? (?:grammar|english|spelling)(?: of (?:the |my |this )?(?:message|draft|text|prompt))?"
                    r"|(?:reframe|rephrase|polish|improve|clean up|rewrite)(?: the| my| this)?(?: message| draft| text| prompt| english)?"
                    r"|make (?:the |my )?english better", c):
        return [{"action": "polish_text"}]

    # PagerDuty triage ("pager duty", "pagerduty", "check alerts", "what paged")
    if re.fullmatch(r"(?:open |start |check |run |do )?(?:pager ?duty|pager|pages?|(?:the |my )?(?:wealth )?alerts?|what paged)"
                    r"(?: alerts?| issues?)?", c):
        return [{"action": "pagerduty"}]

    # Gold CX triage and issue navigation ("gold cx", "issue 666", "ticket 12666")
    if re.fullmatch(r"(?:open |start |check |run |do )?gold[ -]?(?:c\.? ?x\.?|see ?ex|cee ?ex|c x|seeks)(?: issues?)?", c):
        return [{"action": "gold_cx"}]
    m = re.fullmatch(r"(?:open |go to |show |take me to )?(?:the )?(?:issue|ticket)(?: number)? ?-?((?:\d ?){2,6})", c)
    if m:
        return [{"action": "cx_issue", "issue": m.group(1).replace(" ", "")}]

    planned = media_plan(c)
    if planned:
        return planned
    if re.search(r",| and | then ", c) or re.search(r"\b(left|right|top|bottom)\b", c):
        planned = arrange_plan(c, running)
        if planned:
            return planned

    # Main grammar: "<app>, <action>"
    app, rest = split_app(command, running)
    if app == "Slack" and rest:
        # split_app lowercases; take the original-case text after the word "Slack"
        tail = re.sub(r"^\W*(?:please\s+)?slack[\s,:]+", "", command.strip(), flags=re.I)
        planned = slack_plan(tail) or slack_plan("message " + tail)  # "Slack, Jane, <text>"
        if planned:
            return planned
    if app:
        return app_first_plan(app, rest)

    planned = slack_plan(command)
    if planned:
        return planned

    # type in X / start typing in X / dictate in X / write in X
    m = re.fullmatch(FILLER + r"(?:start\s+)?(?:typing|type|dictate|dictating|write|writing)\s+(?:in|into|on|to)\s+" + THE + r"(.+)", c)
    if m:
        app = resolve_app(m.group(1), running)
        return [{"action": "start_typing", "app": app}] if app else None

    # continue dictating where the last prompt went ("continue", "one more prompt", "add to the prompt")
    if re.fullmatch(FILLER + r"(?:continue (?:typing|the prompt|there|my prompt)|keep typing|type more|add more|one more prompt"
                    r"|(?:add|write) (?:more |something )?(?:to|in) (?:the |my |that )?(?:last )?prompt|next prompt)", c):
        return [{"action": "start_typing", "app": "@last"}]

    # start typing / dictation into Paradev
    if re.fullmatch(FILLER + r"(?:type|typing|start typing|i want to (?:start typing|type|give (?:a |the )?prompt)|let me type|"
                    r"take (?:my )?dictation|type for me|start dictation)", c):
        return [{"action": "start_typing", "app": typing_target(context)}]


    # move [app] to the laptop/monitor  |  take/send/put/shift ... to ...
    m = re.fullmatch(FILLER + r"(?:move|take|send|put|shift|throw|bring)\s+(?:(.+?)\s+)?(?:to|on|onto)\s+" + THE
                     + r"(laptop screen|external monitor|external display|big screen|laptop|macbook|mac|monitor|screen|display)", c)
    if m:
        target = TARGET[m.group(2)]
        spoken = re.sub(r"\s+back$", "", m.group(1) or "")
        if not spoken or spoken in ("it", "this", "this window", "the window", "window"):
            return [{"action": "move_window", "target": target}]
        app = resolve_app(spoken, running)
        return [{"action": "move_window", "target": target, "app": app}] if app else None

    # make it smaller / centre it (front window)
    if re.fullmatch(FILLER + r"(?:make (?:it|this|the window) )?(?:smaller|small|normal size|cent(?:er|re)(?: it)?"
                    r"|smaller (?:and )?cent(?:er|re))", c):
        return [{"action": "window_size", "mode": "center"}]

    # full screen [app] / make [app] full screen / maximize [app]
    m = re.fullmatch(FILLER + r"(?:make\s+)?(?:(.+?)\s+)?(full ?screen|maximi[sz]e(?:d)?|fill(?: the)? screen)"
                     + r"(?:\s+(.+))?", c)
    if m and not (m.group(1) and m.group(3)):
        spoken_app = m.group(1) or m.group(3)
        mode = "full_screen" if m.group(2).startswith("full") else "maximize"
        if not spoken_app or spoken_app in ("it", "this", "this window"):
            return [{"action": "window_size", "mode": mode}]
        app = resolve_app(spoken_app, running)
        return [{"action": "window_size", "mode": mode, "app": app}] if app else None

    # open X in/on the monitor|laptop  ->  open, then move that app's window
    m = re.fullmatch(FILLER + r"(?:open|launch|start|bring)\s+(.+?)\s+(?:in|on|to)\s+" + THE
                     + r"(laptop screen|external monitor|external display|big screen|laptop|macbook|monitor|screen|display)", c)
    if m:
        app = resolve_app(m.group(1), running)
        target = TARGET[m.group(2)]
        return [{"action": "open_app", "app": app}, {"action": "move_window", "target": target, "app": app}] if app else None

    # open/launch/start/switch to X
    m = re.fullmatch(FILLER + r"(?:open|launch|start|switch to|go to|show)\s+(.+)", c)
    if m and m.group(1) not in ("typing",):
        app = resolve_app(m.group(1), running)
        return [{"action": "open_app", "app": app}] if app else None

    # quit/close X (app names only; "close this tab" etc. go to Claude)
    m = re.fullmatch(FILLER + r"(?:quit|close|exit|kill)\s+(.+)", c)
    if m:
        app = resolve_app(m.group(1), running)
        return [{"action": "quit_app", "app": app}] if app else None

    return None
