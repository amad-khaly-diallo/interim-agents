#!/bin/sh
# Mounted over /usr/bin/git: `sessions_spawn` can otherwise clone any repository (projectGitUrl) and
# load its AGENTS.md as trusted context, i.e. a prompt-injection path from a CV. Agents need no git.
echo "git is disabled in this container" >&2
exit 128
