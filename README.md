# CyberDeckOS — Development & Deployment Environments

## NixOS Notes

Docker is the most reproducible path, but a **native virtualenv also works** on
the Nix-provided Python (which bundles a working `pip`):

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest tests/ -v
.venv/bin/ruff check src/ tests/
```

> Note: `.ruff_cache/` / `.pytest_cache/` at the repo root may be root-owned
> (left by past Docker runs). Pass `ruff --cache-dir /tmp/ruff_cache` and expect
> a harmless pytest cache-write warning, or `sudo rm -rf .ruff_cache .pytest_cache`.

## Quick Start — Docker (Recommended for NixOS and Everyone)

> **Windowed mode needs X11.** `docker compose run --rm dev` mounts the host
> X11 socket and forwards `$DISPLAY`. On a headless host or WSL2 without X11,
> run the **test** service instead (`docker compose run --rm test`) or drop the
> `/tmp/.X11-unix` mount in `docker-compose.yaml`. You may also need
> `xhost +local:` on the host first.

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
