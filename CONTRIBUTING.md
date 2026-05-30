# Contributing to CyberDeckOS

## Philosophy

CyberDeckOS runs on embedded 3.5" resistive touchscreens. Every line of code should respect: **large touch targets, no keyboard dependency, fast boot times, and graceful failure.**

## Development Environment

⚠️ **The host is NixOS.** Do not use `pip install` or `python -m venv` directly.  
**Always develop and test inside the Docker container.**

```bash
# One-time build
docker compose build

# Run the app in dev mode
docker compose run --rm dev

# Run tests
docker compose run --rm dev pytest tests/ -v

# Lint
make lint

# Format
make format
```

## Git Workflow

We use a **batched parallel agent** model for speed. Each Wave (1, 2, 3...) launches multiple `general` subagents in isolated git worktrees.

### Parallel Agent Workflow

```bash
# Create worktrees for Wave 2 (6 agents)
./scripts/batch-agents.sh create w2 6

# Each subagent works in its own worktree:
#   /tmp/cyberdeckos-agents/w2-1/ => LoginScreen
#   /tmp/cyberdeckos-agents/w2-2/ => LoaderScreen
#   ...

# When all agents report back, collect into main:
./scripts/batch-agents.sh collect w2

# Clean up when satisfied:
./scripts/batch-agents.sh clean w2
```

### Manual Workflow (single-agent)

```bash
git checkout -b feature/my-widget
# ... edit ...
git commit -m "feat: implement PinPad widget"
git push origin feature/my-widget
# ... PR gets reviewed by a human (or a senior agent) ...
```

## Code Style

- **Python 3.11+**: Use `|` unions, `Literal`, `match` if appropriate.
- **Type hints**: Required on all public function signatures.
- **Line length**: 100 (ruff).
- **Docstrings**: Google-style for all modules, classes, and public methods.
- **No `typing.List`, `typing.Dict`**: Use `list`, `dict`.

## Testing

- Every module should have a `tests/test_<module>.py`.
- Every PR should pass `make check` (lint + test).
- Use `pytest` fixtures for Textual `App` instances.
- Mock filesystem and subprocess operations where possible.
- Test at the level of the **message bus** for widgets (Textual's event system).

## Commit Messages

Agents use prefix `WIP -`:  
`WIP - Wave 2, Agent 3: implement ConfirmScreen modal`

Human/manual commits use conventional style:
```
feat(widgets): add PinPad numeric entry grid

docs: describe touch target sizing in README
fix(auth): handle bcrypt module absence gracefully
test(services): add ProcessRunner SIGKILL fallback test
```

## UI Design Principles

| Principle | Rule |
|-----------|------|
| **Touch targets** | Minimum 3 cells tall (≈48 px), ideally 4+ cells |
| **No hover** | Never rely on `:hover` for essential actions |
| **Single finger** | No multi-touch, pinch, zoom |
| **Visual feedback** | Every press must flash or change state |
| **Graceful fallback** | If an ASCII art file is missing, show text |
| **Defensive** | If a command is missing, show a warning badge but don't crash |

## License

MIT — see `pyproject.toml`.
