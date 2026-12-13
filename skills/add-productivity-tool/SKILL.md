---
name: add-productivity-tool
description: Add a new tool to this productivity repo the house way — the tool itself, a docs/<tool>.md with full build context, a skill under skills/, a setup script if it changes the Mac, and README rows — so anyone (or Claude) can install, use and extend it later. Invoke for "add a new tool to hypermax", "build me a shortcut for X and add it to the repo", "document this tool", "make a skill for this feature".
---

# Add a tool to this repo

Every tool here ships as **four parts**, so someone who clones the repo, or Claude in a later session, can use it without having been in the conversation where it was built.

| Part | Where | Holds |
|---|---|---|
| Tool | its own folder (e.g. `raycast-scripts/`) | The code. Shared logic in one helper, thin entry points |
| Context doc | `docs/<tool>.md` | What it does (table), files, how it works, **why it's built this way (what was tried and failed)**, permissions, how to test, limits |
| Skill(s) | `skills/<tool>-setup/SKILL.md`, and `skills/<tool>-extend/SKILL.md` if people will change it | Step-by-step instructions Claude follows to install or extend it, with exact commands and how to verify each step |
| Setup script | `setup/install-<tool>.sh` (+ an undo script if it changes system settings) | Everything that can be automated from a shell. Idempotent; prints the manual steps that are left |

Then add a row to the **Tools** table in `README.md`.

## Standards

- **Portable.** No `/Users/<name>` paths, usernames, emails, tokens or company details in the code, docs or skills. Use paths relative to the repo (`$(dirname "$0")`, `git rev-parse --show-toplevel`). The repo is public.
- **Detect, don't hardcode.** Read machine-specific values (screens, Dock, app paths) at run time.
- **Say why.** The "why it's built this way" section is the most valuable part of a doc. Write down every approach that failed and the reason.
- **Show it works.** Each skill ends with a check that proves the result: a command and its expected output, not "should work".
- **Be careful with system changes.** Anything that changes macOS settings is opt-in (a flag), says what it disables, and has an undo script. A skill asks the person before running it.
- **Skill frontmatter:** `name` in kebab-case matching the folder; `description` says what it does and lists the phrases that should trigger it.

## Checklist before committing

- [ ] Tool tested for real on this Mac (not just syntax-checked)
- [ ] `docs/<tool>.md` written, including the failed approaches
- [ ] Skill(s) written; every command in them was run once
- [ ] Setup script is idempotent (`bash -n` passes and a second run changes nothing)
- [ ] README Tools table updated
- [ ] `grep -rn "/Users/" .` finds only example output, no real paths
