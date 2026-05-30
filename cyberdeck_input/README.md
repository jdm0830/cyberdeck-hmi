# cyberdeck-input

Shared, dependency-light (`pydantic` only) source of truth for the A5E
ESP32-C3 controller's `input-map.json` — the file the
[`cyberdeck-inputd`](../../a5e-cyberdeck/input/host/cyberdeck-inputd.py) daemon
hot-reloads and the [CyberDeckOS TUI](../) Settings screen edits.

Both sides import the same schema + atomic store so they can't drift:

```python
from cyberdeck_input import InputSettingsStore, InputDeviceConfig, resolve_input_map_path

store = InputSettingsStore()          # resolves $CYBERDECK_INPUT_MAP / /etc/cyberdeck / ~/.config
cfg = store.load()                    # InputDeviceConfig (defaults if missing/invalid)
cfg.buttons["A"] = "KEY_ENTER"
store.save(cfg)                       # atomic write -> daemon hot-reloads
```

The daemon installs just this package (no textual):

```sh
pip install /opt/cyberdeck/cyberdeck-input    # or: pip install ./cyberdeck_input from the cyberdeck-tui repo
```

## Schema
- `buttons`: `A,B,SW,S1,S2,S3,S4` → evdev `KEY_*` names (`""` = unbound). Order = `btnbits` bit0..bit6.
- `stick` (dpad): `center`/`deadzone` in ADC units (0..1023), `repeat_ms`, `invert_y`, `up/down/left/right`.
- `pot`: `mode` = `wheel|keys|off`, `step` (ADC units), `up`/`down`.

Serial port/baud are NOT in the map — the daemon reads `$CYBERDECK_PORT` / `$CYBERDECK_BAUD`.
