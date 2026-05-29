# CyberDeckOS — Development & Deployment Environments

## NixOS Notes

**NixOS host is missing standard Python tooling** (`venv`, `pip`, `pytest` may not be available or behave unexpectedly).  
**Always use Docker for development and testing.** Native `python -m venv` execution will fail on this host.

## Quick Start — Docker (Recommended for NixOS and Everyone)

Build the dev container once:

```bash
docker compose build
```

Run the application in windowed mode (for development):

```bash
docker compose run --rm dev
```

Run tests:

```bash
docker compose run --rm dev pytest tests/ -v
```

Interactive shell inside the container:

```bash
docker compose run --rm dev bash
```

## Alternative — Nix Shell

If you prefer native Nix, use the provided `shell.nix`:

```bash
nix-shell shell.nix
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

⚠️ This still requires `pip` inside the Nix shell. The Docker workflow is preferred.

## Deploying to Hardware (Target Pi)

The Docker images are for **development only**. The Pi target runs standard Linux (not NixOS) and uses the systemd service defined in `scripts/install.sh`.

```bash
# On target Pi (Debian/Ubuntu/Raspberry Pi OS)
sudo ./scripts/install.sh
```

## Development Commands

| Command | Purpose |
|---------|---------|
| `docker compose run --rm dev` | Run app in windowed mode |
| `docker compose run --rm dev python -m src.main --config ./cyberdeck.yaml.example --windowed` | Run with specific config |
| `docker compose run --rm dev pytest tests/ -v` | Run test suite |
| `docker compose run --rm dev ruff check src/` | Lint |

## Configuration

Copy `cyberdeck.yaml.example` to `cyberdeck.yaml` and customize. The entire UI is YAML-driven.

See `PLAN.md` for the full architecture.
