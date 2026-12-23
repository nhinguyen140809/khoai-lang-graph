# Agent skills (do not merge)

This branch is never merged into `main`. It holds the skills, and the MCP
configuration, that coding agents load while working on this repository. Each
skill is a copy of a third-party or personal skill and keeps its own LICENSE.

## Contents

- `.claude/skills/`: code review (`awesome-code-review`), readable code,
  naming and refactoring (`clean-code`, `naming`, `fowler-refactor`), prompts
  that a model reads (`prompt-writing`), design
  (`solid-principles`, `design-patterns`, `architecture-review`), backend
  architecture (`architecture-patterns`, `clean-architecture-python`,
  `evolutionary-modular-architecture`, trimmed to what applies to this Python
  backend, with their local rules at the top), web app
  (`feature-sliced-design`, `react-foundation-review`,
  `vercel-react-best-practices`, `vercel-composition-patterns`,
  `vercel-react-view-transitions`, `vercel-web-design-guidelines`), motion
  (`micro-interaction`, `accessible-animation`), Java-based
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
