# Agent skills (do not merge)

This branch is never merged into `main`. It holds the skills, and the MCP
configuration, that coding agents load while working on this repository. Each
skill is a copy of a third-party or personal skill and keeps its own LICENSE.

## Contents

- `.claude/skills/`: code review (`awesome-code-review`), design
  (`solid-principles`, `design-patterns`, `architecture-review`), Java-based
  checklists used for their principles (`concurrency-review`,
  `logging-patterns`, `test-quality`), LangChain (`langchain-build-agent`) and
  context engineering (`context-*`, `memory-systems`, `tool-design`,
  `harness-engineering`, `evaluation`).
- `.mcp.json`: the LangChain documentation servers.

## Use the skills on another branch

Copy the files into the working tree without staging them, and keep git from
listing them:

    git restore --source dnm/claude/skills --worktree -- .claude/skills .mcp.json
    echo ".claude/skills/" >> .git/info/exclude
    echo ".mcp.json" >> .git/info/exclude

Run the first command again to update the copy. Start a new agent session to
load the skills.

## Update a skill

Commit the change on this branch only, as a `chore:` commit, and copy it again
with the command above. A skill from an upstream repository is updated from
that repository, not edited here.
