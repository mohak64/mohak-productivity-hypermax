"""Voice editing of the text being dictated (a prompt box, a Slack draft…).

`edit_plan(phrase)` turns a phrase that is ONLY an editing command ("delete last two words",
"scratch that", "clear everything") into key presses. Anything longer or different returns
None and is typed as dictation, so normal sentences are never mistaken for commands."""
from __future__ import annotations

import re

NUM = {"one": 1, "a": 1, "two": 2, "to": 2, "too": 2, "three": 3, "four": 4, "for": 4, "five": 5, "six": 6,
       "seven": 7, "eight": 8, "nine": 9, "ten": 10}
DEL = r"(?:delete|remove|erase|backspace|cut|clear)"


def normalise(phrase: str) -> str:
    """lower-case, no punctuation, "please"/"jadoo" dropped, repeated words collapsed ("clear clear")."""
    words = re.sub(r"[^a-z0-9 ]", " ", phrase.lower()).split()
    words = [w for w in words if w not in ("please", "jadoo", "jaadu", "jadu")]
    out = [w for i, w in enumerate(words) if i == 0 or w != words[i - 1]]
    s = " ".join(out)
    # leading politeness/fillers: "can you clear the last word", "now delete last line", "ok undo"
    return re.sub(r"^(?:(?:can|could|would) you |(?:and|now|just|ok|okay|also|then) )+", "", s)


def edit_plan(phrase: str) -> list | None:
    """Key presses (strings like "option+delete") or the special ("scratch",) for the phrase, or None."""
    if "\n" in phrase and not phrase.replace("\n", "").strip():
        return ["shift+return"] * phrase.count("\n")  # the recogniser already turned "new line" into "\n"
    p = normalise(phrase)
    if re.fullmatch(rf"(?:{DEL}|clear) (?:it |that )?(?:all|everything|the (?:whole )?(?:draft|text|message|prompt|box))"
                    r"|clear|clear it|clear that|start over|clear all|erase all|delete all", p):
        return ["cmd+a", "delete"]
    m = re.fullmatch(rf"{DEL} (?:the )?(?:last|previous) (?:(\w+) )?words?", p)
    if m:
        n = int(m.group(1)) if (m.group(1) or "").isdigit() else NUM.get(m.group(1) or "one", 1)
        return ["option+delete"] * min(n, 30)
    if re.fullmatch(rf"{DEL} (?:the )?(?:last|previous) word", p):
        return ["option+delete"]
    if re.fullmatch(rf"{DEL} (?:the )?(?:last|previous|this) line", p):
        return ["cmd+shift+left", "delete", "delete"]  # the line, then the line break before it
    if re.fullmatch(rf"scratch that|{DEL} (?:that|the last (?:sentence|part|bit|phrase))|{DEL} what i (?:just )?said", p):
        return [("scratch",)]
    m = re.fullmatch(r"(?:strike|strike through|strikethrough|cut|bold|italic|italicise|italicize)(?: out)? (?:the )?"
                     r"(?:complete |whole |entire )?(first|last) line|mark (?:the )?(?:complete |whole )?(first|last) line (?:as )?"
                     r"(?:strike|strikethrough|struck|cut|bold)", p)
    if m:
        which = m.group(1) or m.group(2)
        fmt = "cmd+b" if "bold" in p else "cmd+i" if "italic" in p else "cmd+shift+x"
        sel = ["cmd+up", "cmd+shift+right"] if which == "first" else ["cmd+down", "cmd+shift+left"]
        return sel + [fmt, "cmd+down"]  # select that line, format it, back to the end
    if p in ("undo", "undo that", "undo it"):
        return ["cmd+z"]
    if p in ("redo", "redo that"):
        return ["cmd+shift+z"]
    if p in ("new line", "next line", "new paragraph", "line break"):
        return ["shift+return"]  # Shift+Enter: a new line that never sends
    if re.fullmatch(r"(?:go|move|jump) to (?:the )?(?:end|bottom)", p):
        return ["cmd+down"]
    if re.fullmatch(r"(?:go|move|jump) to (?:the )?(?:start|beginning|top)", p):
        return ["cmd+up"]
    if re.fullmatch(r"(?:fix|correct) (?:the |my )?(?:grammar|english|spelling)|(?:reframe|rephrase|polish|improve) (?:it|this|that|the (?:message|draft|text|prompt))", p):
        return [("polish",)]
    return None
