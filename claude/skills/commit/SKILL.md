---
name: commit
description: Commit the current changes on the current branch with a generated commit message.
disable-model-invocation: true
context: fork
model: haiku
effort: low
argument-hint: [-d]
allowed-tools: Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git add:*), Bash(git commit:*)
---

Commit all current changes on the current branch.

1. Run `git status`, `git diff HEAD` and `git log -n 10 --oneline` to see the changes and the repo's commit message style.
2. Stage all changes, including untracked files. Skip anything that looks like secrets (`.env`, credentials, keys) and mention it.
3. Write a single-line commit message matching the repo's existing style, focused on *why*. Keep it under 72 characters and name only the main change; leave secondary changes out instead of chaining them with "and". Add a body only if the arguments ask for a description (`-d`).
4. Commit. Never switch branches, amend, push, or skip hooks.
5. If a hook fails, report the error and stop.

Reply with only the commit hash and summary line.

Arguments: $ARGUMENTS
