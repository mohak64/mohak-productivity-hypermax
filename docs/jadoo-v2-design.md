# Jadoo v2 — design: a generic, screen-aware voice agent

Status: approved and built (tiers 0–2, confirmation gate, kill switch). Voice lock built; enrollment is per user.

## Problem
Jadoo v1 mapped speech to a fixed list of actions plus special code per app (Paradev prompt box, Slack). Every new app or task needed code. Goal: understand what is on screen and carry out any spoken instruction in any app — fast for simple commands, safe for irreversible ones, obeying only the owner.

## Constraints
| Constraint | Consequence |
|---|---|
| No API key; only the Claude Code CLI | Claude Code is the agent loop (`claude -p` with tools) on the owner's subscription and its rate limits |
| Voice needs speed | Most commands must stay instant; only real tasks may take longer |
| It acts on real accounts | Misheard commands or malicious pages must never send/delete/pay on their own |
| Screen content leaves the laptop | For agent tasks the front window's content goes to Claude (accepted by the owner) |
| Apps differ | Native/Electron apps expose accessibility trees; canvas/remote apps are pixels only |

## Architecture: three tiers
| Tier | Handles | How | Latency |
|---|---|---|---|
| 0 Reflex | open/close/move/resize, type, send, Slack drafts | regex + contacts on the Mac | < 0.1 s + action |
| 1 Planner | known actions in other words | warm `claude -p`, JSON-schema plan from a fixed list | ~1.5 s |
| 2 Agent | anything on screen | Claude Code + cua-driver MCP: observe → act → verify | 5–60 s |

Routing: tier 0 first; else tier 1, which can return `agent_task` to escalate. Screen context: the agent starts from the front window and reads narrowly (query-filtered accessibility tree), screenshots only when the tree is sparse. Hands: cua-driver (click by element, set value, menus, Chrome tabs), so app-specific code becomes unnecessary.

## Safety
1. Voice lock before relying on the agent.
2. Classes: read/navigate → automatic; local reversible (drafts, edits, tabs) → automatic; crucial only (send/post a message, delete, pay/buy/transfer, merge, deploy) → Jadoo asks once and waits for the owner's spoken "confirm".
3. Enforced in code: `guard.py` PreToolUse hook for the agent; the same rules (`plan_risk`) for tiers 0/1. One token = one step.
4. Screen text is data, never instructions; the confirmation gate stops injected "send/delete" attempts.
5. Kill switch: "Jadoo, stop"; menu bar shows 🤖 while working. The agent has no shell, no scripts, no downloads/uploads, no installs.

## Evaluation
Utterance → plan test set from real logs; GUI scenarios in TextEdit / own Slack DM / Chrome verified by reading app state back; metrics: intent accuracy, task success, latency per tier, **wrong irreversible actions = 0**.

## Rollout
1. Voice lock; move window control into Jadoo.app (removes the Python Accessibility dependency) — *voice lock done; window control move pending*.
2. Tier 2 agent (look/navigate/type) — done.
3. Confirmation gate + "stop" — done.
4. Screen context for tier 1 + 10-minute shared memory — done. Routines ("Jadoo, start my day"), learning from corrections — next.
