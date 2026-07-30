# fb HMI — Icon & Modular Tool-Definition Plan

Goal: make every screen past the home menu *shine* instead of showing bare text
tiles ("hercules mode"). Two coordinated pieces:

1. **Modular tool definitions** — the 151 tools move out of one Python literal
   into 20 per-category YAML files, each tool carrying an icon + real tunables.
2. **A full drawn icon set** — a distinct procedural icon for every tool and
   every category, wired through every tile/list on the panel.

Decisions locked with the user (2026-07-30):

- **Procedural drawers**, not raster assets. Icons stay Pillow-drawn (retune with
  the theme, crisp at any size, one small function each).
- **One YAML file per category** (20 files) — the natural "sub-project" unit.
- **A distinct icon per tool** (151), each defaulting sensibly but individually
  assigned. Tools do *not* just inherit the category glyph.

---

## Where things stand today (the honest baseline)

- **Tools are a single Python literal.** `src/toolkit.py :: TOOLKIT` is a list of
  `(cat_id, label, emoji, [(slug, label, (exec, interactive))])`. A tool's whole
  definition is 4 fields: slug, label, command, and a capture-vs-interactive
  flag (`cap()` / `term()`). No icon, no description, no install override, no
  danger flag. `build_explore()` inflates it into `MenuItem`s at runtime.
- **The category emoji never reaches the panel.** `src/fb/catalog.py`
  `category_screen()` builds tiles with only `id/label/action`; the 🔍 is dropped.
- **The tile pipeline is fine and already icon-aware.** A screen has
  `items: [ItemDef]` + one `grid` region; `src/fb/paginate.py :: expand()` lays
  each item out as tile regions. `ItemDef.icon` (a name string) already renders
  icon-left + label when set — it just isn't being fed on most screens.
- **Icons are hand-drawn, ~14 of them.** `src/fb/icons.py` has a `_DRAWERS`
  registry of small Pillow functions (wifi, gear, compass, battery, the BT rune,
  …) plus a hardcoded `_ICON_HUE` table. No PNG/SVG tool icons exist anywhere
  (`assets/` only holds `jack.png` + DEFCON logos).

**Who has icons now vs not:**

| Surface | Icons today |
|---|---|
| Home menu (6 tiles) | ✅ drawn (`menu.yaml`) |
| Status bar | ✅ drawn (net/bt/battery/jobs/clipboard, `layout.py`) |
| Explore categories (20) | ❌ none — bare centered labels |
| Category tool lists (151) | ❌ none — bare labels |
| Settings (9) | ⚠️ fake — unicode glyph inside the label string (`▦ System Info`) |
| Net Modes (4), Power (2) | ⚠️ fake — glyph-in-label |
| Tool detail, Controls, Network rows, Welcome, BT devices, Jobs | ❌ none |

---

## Part A — Modular tool definitions (data)

### File layout

```
toolkit/
  recon.yaml      dns.yaml       net.yaml        web.yaml
  passwords.yaml  wifi.yaml      sniff.yaml      pentest.yaml
  forensics.yaml  reversing.yaml bt.yaml         radio.yaml
  system.yaml     hw.yaml        files.yaml      gps.yaml
  apps.yaml       games.yaml     qr.yaml         wordlists.yaml
```

One file per category = the modular component. Editing "Recon" means opening one
reviewable file.

### Schema — a category file

```yaml
id: recon
label: Recon
icon: crosshair          # the category's own drawn icon (Explore grid tile)
hue: "#ff6b57"           # category color family; default hue for its tools
order: 10                # sort position in the Explore grid
tools:
  - id: nmap
    label: nmap (LAN sweep)
    exec: nmap -sn 192.168.1.0/24
    mode: capture        # capture | interactive  (replaces cap()/term())
    icon: radar-sweep    # this tool's OWN glyph
    icon_color: "#ff6b57"  # optional; defaults to the category hue
    badge: null          # optional chip: ref | live | wizard
    root: false          # prefixes sudo; keeps it out of the command string
    package: null        # install override; else derived from the binary name
    about: "Ping-sweep the local /24 for live hosts."   # tool-detail blurb
```

Field notes:

- **`mode`** collapses today's `cap()`/`term()` helpers into data. `capture` →
  `bash -c`-wrapped, shown in the linkified `CommandOutputScreen`; `interactive`
  → real-tty handoff. The `bash -c` wrapping moves into the loader so the YAML
  stays a clean command line.
- **`root`** replaces hand-written `sudo ` prefixes so the "installed?" check and
  the displayed command both see the real binary first.
- **`package`** is an *override* only; the existing `tool_catalog` binary→package
  derivation stays the default (nothing to duplicate for the common case).
- **`about`** finally gives the tool-detail screen something to say besides the
  command — see Part C.

### Model + loader

- New pydantic models in `src/models.py` (or a new `src/tooldata.py`):
  `ToolDef` and `ToolCategory`, mirroring the schema, validated on load.
- `src/toolkit.py` keeps its public surface: `TOOLKIT` and `build_explore()` are
  rebuilt to *read the YAML files* and produce the same `MenuItem` tree
  downstream. **Nothing in `catalog.py` / `menu.py` / the install path needs to
  change to consume the new data** — only to surface the new fields (icon, about).
- Load order = `order` then filename, so a new category is a new file (matches
  the "modules auto-appear" decision already in Brain).

### Migration

Mechanical, one category at a time: transcribe each `TOOLKIT` tuple into its
YAML file, `cap(...)`→`mode: capture`, `term(...)`→`mode: interactive`, split any
leading `sudo ` into `root: true`, attach the `icon`/`icon_color` from the catalog
(Part D). A test asserts the YAML-built tree matches the old literal's
`(id, label, exec, terminal)` for every tool so the migration is provably
lossless before icons are added.

---

## Part B — The icon engine

Keep the existing `icons.render(name, state, size, prefs, color, frame)` entry
point and the `_DRAWERS` registry. Grow it:

1. **Glyph registry, not a hue table.** Today `_ICON_HUE` bakes a color per icon
   name. The new tools carry their hue in *data*, so the per-tool hue flows in as
   the `color` argument (already supported). `_ICON_HUE` stays only as the
   fallback for the chrome icons that have no data row.
2. **~150 new drawer functions**, one per glyph in the catalog, each a small
   two-tone `ImageDraw` routine on the 22px grid like the existing ones. Sibling
   tools that share a family shape are separated by a distinct glyph and/or a hue
   shade (the catalog guarantees no duplicate `(glyph, hue)` within a category).
3. **`ItemDef` gains `icon_color`** (`src/fb/models.py`): the tile row stays a
   neutral `surface`, the little app-icon on its left carries the tool's hue,
   and the label keeps its own `color`. `paginate.expand()` threads
   `item.icon_color` into the icon spec (one-line change beside the existing
   `if item.color` block).
4. **A contact-sheet preview harness** — `tools/render_icon_sheet.py` renders
   every glyph (all sizes/states) to one PNG for eyeball review. This is how the
   set gets validated off-deck without lying about glass (per the project's
   "fb0 memory ≠ glass; render to PNG and ask" rule). `icons.icon_names()`
   already enumerates the registry for tests.

Test: every `icon` / `icon_color` referenced by any category YAML must resolve to
a real drawer (a data↔engine contract test), so a typo fails CI, not the panel.

---

## Part C — Every place an icon must be wired (checklist)

- [ ] **Explore grid** (`screens/explore.yaml` → prefer building it from the
      category files so it can't drift): each tile gets the category `icon` + `hue`.
- [ ] **Category tool lists** (`src/fb/catalog.py :: category_screen`): set
      `icon`/`icon_color` per tool from the YAML. This is the single biggest visual win.
- [ ] **Tool detail** (`catalog.py :: tool_screen`): add a large header icon +
      the new `about` blurb above the COMMAND/STATUS block.
- [ ] **Settings grid** (`screens/settings.yaml`): drop the `▦ ☀ ◷ …` glyph-in-label
      hack; give each of the 9 items a real `icon:` (sysinfo, display, theme, vpn,
      input, screensaver need new drawers; clock/jobs/settings/bluetooth exist).
- [ ] **Controls** (`src/fb/panels.py :: controls_screen`): wifi / bluetooth /
      airplane / volume tiles get icons (airplane + volume are new drawers).
- [ ] **Net Modes** (`screens/netmodes.yaml`): hotspot / share / bridge / stop.
- [ ] **Power** (`screens/power.yaml`): reboot (`power`-ish) / power-off icons.
- [ ] **Network rows** (`panels.py :: network_screen`): draw wifi/eth per row
      instead of the text `iface.icon` glyph.
- [ ] **Bluetooth devices** (`src/fb/bluetooth_panel.py`): a bt/device icon per row.
- [ ] **Jobs list** (`settings_panels.py`): running/done status icon per job.
- [ ] **Clipboard** (`panels.py :: clipboard_screen`): already sets
      `icon: clipboard` — leave as-is (or vary by value kind later).

New chrome/settings/controls glyphs needed beyond the tool catalog: `sysinfo`
(monitor), `display` (sun/brightness), `theme` (palette), `vpn` (shield),
`input` (keyboard), `screensaver` (moon), `airplane` (plane), `volume` (speaker),
`hotspot`, `share`, `bridge`, `stop`, `reboot`.

---

## Part D — The icon catalog

Every tool → its own glyph, hue, and a concrete draw-hint (the primitives to
draw at 22px). Reused existing drawers: `wifi`, `eth`, `bluetooth`. Everything
else is a new drawer to write in `src/fb/icons.py`.

### Recon / DNS / Net / Sniff (39 tools)

| cat | tool_id | glyph | hue | draw_hint |
|---|---|---|---|---|
| recon | nmap | radar-sweep | `#ff6b57` | circle outline, filled wedge sweeping from center, one dot on rim |
| recon | nmapsv | radar-bars | `#ff7f66` | quarter-circle arc top, three ascending vertical bars beneath it |
| recon | masscan | ray-fan | `#ff5540` | filled dot left, five diverging rays with arrowheads rightward |
| recon | netdiscover | magnifier-dots | `#ff8a5c` | magnifier circle with diagonal handle, three dots inside lens |
| recon | arpscan | mac-tag | `#e8604b` | angled tag outline with hole dot, two short dashes across it |
| recon | fping | stacked-pulses | `#ff9a70` | three stacked horizontal lines, each broken by one upward spike |
| recon | nbtscan | monitor-tag | `#d95a45` | small monitor on stand, tiny tag square at top-right |
| recon | enum4linux | folder-share | `#ff7a70` | folder outline with two right-pointing arrows exiting its edge |
| recon | reconng | spider-web | `#ff5a5a` | corner web: three nested arcs crossed by three radials, center dot |
| recon | dmitry | dossier-card | `#ffa07f` | card rectangle, circle top-left, two horizontal lines beside it |
| recon | whois | seal-ribbon | `#cf5340` | notched circle seal outline, two short ribbon tails below |
| dns | dig | shovel | `#4cc4ff` | diagonal shaft with T-grip top, trapezoid blade at lower end |
| dns | host | globe-pin | `#38b8f5` | circle with meridian + equator, teardrop pin beside |
| dns | nslookup | magnifier-globe | `#5fd0ff` | magnifier, lens contains one vertical ellipse and horizontal line |
| dns | dnsenum | list-branch | `#2fa8ea` | vertical line, three horizontal stubs each ending in a dot |
| dns | dnsrecon | binoculars | `#6cd8ff` | two circles side by side, short bridge, two stubby barrels above |
| dns | dnsmap | map-fold | `#45b6e8` | rectangle with two zigzag fold creases, dot marker inside |
| dns | fierce | claw-marks | `#7ae0ff` | three parallel diagonal tapered slashes, uneven lengths |
| dns | dnstracer | chain-links | `#2b9fdc` | three interlocking oval links diagonal, arrowhead at upper end |
| net | ip | addr-card | `#3ff0c8` | rounded rectangle with tab on left edge, three short dashes inside |
| net | iproute | signpost | `#2fd9b6` | vertical post, two arrow boards pointing opposite directions |
| net | ifconfig | eth | `#57f5d3` | existing ethernet/RJ45 glyph |
| net | ss | socket-outlet | `#22c9a8` | rounded square plate, two vertical slots, circle hole below |
| net | netstat | bars-arrow | `#4affd8` | three ascending bars, small up-arrow above the tallest |
| net | arp | table-rows | `#35e0bf` | rectangle split into three rows, a dot at left of each |
| net | ping | ping-echo | `#2ce0c0` | filled dot left, three concentric arcs opening rightward |
| net | mtr | hop-bars | `#66ffe0` | vertical column of three dots, three bars of differing length right |
| net | traceroute | waypoint-path | `#1fc4a6` | zigzag line with dots at bends, small triangular flag at end |
| net | nethogs | gauge-needle | `#52ecc9` | semicircle arc with three ticks, needle from center dot |
| net | iftop | dual-bars | `#7dffe8` | two stacked bars, top ends in right arrow, bottom in left arrow |
| net | iptraf | graph-plot | `#17b899` | rectangle with faint grid, rising jagged polyline across it |
| net | ncat | cable-plug | `#8bffee` | two-prong plug body with looping curved cable tail below |
| sniff | tcpdump | packet-drop | `#ff9f43` | small rectangle with two dashes, two teardrops falling below |
| sniff | tshark | shark-fin | `#ffb35e` | tall curved triangular fin above two short wave lines |
| sniff | ettercap | line-tap | `#ff8c2b` | horizontal wire, box clamped mid-span, short lead dropping down |
| sniff | bettercap | crosshair-packet | `#ffc383` | circle crosshair with four spokes, small rectangle centered |
| sniff | arpspoof | mask-band | `#ff7a1a` | curved domino mask with two eye holes, pointed outer corners |
| sniff | mitmproxy | proxy-detour | `#ffd199` | arrow bends up through a small square, bends down, arrowhead right |
| sniff | netsniff | funnel-packets | `#e88a22` | wide funnel, three squares entering top, one leaving spout |

### Web / Passwords / Exploit / Reversing / Forensics (32 tools)

| cat | tool_id | glyph | hue | draw_hint |
|---|---|---|---|---|
| web | nikto | shield-scan | `#c792ff` | shield outline, three horizontal scan lines, dim lower half |
| web | sqlmap | db-inject | `#b06bff` | database cylinder, two band ellipses, needle arrow piercing top |
| web | gobuster | battering-ram | `#d3a6ff` | thick horizontal beam with pointed tip striking a vertical door line |
| web | dirb | folder-tree | `#a97cff` | tabbed folder, two elbow branch lines to small squares right |
| web | ffuf | wildcard-burst | `#e0b6ff` | six-spoke asterisk between two dim square-bracket strokes |
| web | wfuzz | wordlist-bolt | `#bd8cff` | three stacked list bars, zigzag lightning bolt crossing diagonally |
| web | whatweb | fingerprint | `#caa0ff` | four nested concentric arcs open at bottom, one center ridge |
| web | wpscan | globe-magnifier | `#9f6bff` | circle with two latitude lines, magnifier lens + handle overlapping |
| web | commix | prompt-needle | `#d8b0ff` | terminal box with chevron prompt, needle arrow stabbing down inside |
| web | wapiti | spider-web | `#b57eff` | corner web: three quarter arcs, three spokes, small spider dot |
| passwords | hydra | hydra-heads | `#ffd166` | three S-curved necks from a base bar, each ending in a dot head |
| passwords | john | key-broken | `#f0be4d` | key ring circle, toothed shaft, zigzag break splitting the shaft |
| passwords | hashcat | hash-bolt | `#ffc94d` | hash of four crossed bars, lightning bolt over its center |
| passwords | medusa | snake-head | `#e8b95c` | circle head with two eye dots, five short wavy tendrils above |
| passwords | crunch | funnel-list | `#ffdc8a` | wide funnel narrowing to spout, three short lines dropping below |
| passwords | cewl | doc-arrow | `#f5c96f` | document with folded corner, two lines, arrow exiting right edge |
| passwords | hashid | hash-magnifier | `#ffe0a0` | hash sign with magnifier lens + handle over lower-right corner |
| passwords | hashidentifier | hash-query | `#e6b451` | hash sign with question-mark arc and dot at upper-right |
| pentest | searchsploit | search-exploit | `#ff5c57` | magnifier lens with handle, small spark burst inside the lens |
| reversing | radare2 | hex-cube | `#9d7bff` | hexagon outline with three inner spokes as isometric cube faces |
| reversing | gdb | bug | `#8a66f5` | oval body with center split, six short legs, two antennae |
| reversing | ltrace | chain-links | `#b193ff` | two interlocking rounded-rectangle links, right dim, left bright |
| reversing | strace | step-trace | `#a385ff` | descending staircase polyline to an arrowhead, dim dotted axis |
| reversing | objdump | chip-arrow | `#7f5ce6` | square chip with pins both sides, downward arrow through middle |
| reversing | ropper | gadget-hop | `#c0a8ff` | three small squares in a row joined by two curved hop arrows |
| forensics | binwalk | sig-scan | `#7dff5c` | long bar split into five blocks, bright caret marking one |
| forensics | foremost | carve-scissors | `#9dff7d` | two circles with crossed blades, dim dashed cut line behind |
| forensics | exiftool | photo-meta | `#63e04a` | photo rectangle with mountain + sun dot, small corner tag |
| forensics | steghide | photo-lock | `#8fff6e` | photo with mountain, padlock shackle + body over the corner |
| forensics | scalpel | scalpel-blade | `#6bdd52` | angled triangular blade with notch, thin handle lower-left |
| forensics | testdisk | disk-wrench | `#a8ff8c` | platter circle with hub, open-jaw wrench crossing diagonally |
| forensics | ddrescue | disk-clone | `#5ecc47` | two stacked disk cylinders, curved arrow sweeping upper to lower |

### Wi-Fi / Bluetooth / Radio / GPS (23 tools)

| cat | tool_id | glyph | hue | draw_hint |
|---|---|---|---|---|
| wifi | nmtui | wifi | `#5cff8f` | existing three stacked arcs over a dot |
| wifi | wavemon | signal-bars | `#54f58a` | four rising vertical bars, tallest right, flat baseline |
| wifi | airmon | antenna-mast | `#63ff9d` | vertical mast, two side arcs right, small tripod base |
| wifi | airodump | scope-sweep | `#4ce884` | circle with rotating radar spoke plus one blip dot |
| wifi | aircrack | key-crack | `#7dffab` | key with round bow, jagged split across the shaft |
| wifi | wifite | crosshair-auto | `#3fdd79` | circle crosshair, four tick marks, filled center dot |
| wifi | reaver | pin-pad | `#8affbc` | 2x3 grid of small squares, one square filled bright |
| wifi | bully | ram-hammer | `#35d271` | tilted hammer head rectangle on a diagonal handle line |
| wifi | mdk4 | burst-x | `#a2ffcb` | center dot with four diverging arrow lines, jagged tips |
| bt | btctl | bluetooth | `#4a9eff` | existing bluetooth rune |
| bt | btmon | trace-line | `#3f8fe8` | horizontal baseline with sharp packet spikes, right arrow |
| bt | hciconfig | chip-radio | `#63b2ff` | small chip square, side pin ticks, one arc above |
| bt | hcitool | scan-ring | `#2f7fd6` | concentric arcs from a left node, three dots scattered right |
| bt | l2ping | ping-echo | `#7fc4ff` | dot left, arrow right, mirrored return arrow beneath |
| bt | sdptool | list-tree | `#98d4ff` | vertical spine, three branch lines each ending in a square |
| radio | rtl433 | dongle-stick | `#2bd4c0` | rectangle USB body, stub connector left, short whip antenna |
| radio | rtlpower | spectrum-hump | `#22bfae` | axis baseline under wide bell curve with two small peaks |
| radio | rtltest | pulse-check | `#4de3d2` | flat line breaking into single tall pulse, tick mark right |
| radio | hackrf | radio-tower | `#6ff0e2` | tall lattice triangle tower, two broadcast arcs at apex |
| gps | cgps | crosshair-fix | `#57e0ff` | circle with cross lines, filled center dot, four ticks |
| gps | gpsmon | satellite | `#3fc9ee` | small body box, two angled solar panels, thin dish stub |
| gps | gpspipe | stream-nmea | `#7fe9ff` | three stacked dashed lines flowing right into an arrowhead |
| gps | gpsd | satellite-dish | `#9defff` | tilted parabola arc on a stand, feed dot, one signal tick |

### System / Hardware / Files (28 tools)

| cat | tool_id | glyph | hue | draw_hint |
|---|---|---|---|---|
| system | htop | bars-rising | `#6cc0ff` | three ascending vertical filled bars on a baseline |
| system | btop | gauge | `#4fb3ff` | semicircle arc with a needle from a center hub dot |
| system | iotop | arrows-updown | `#7fcaff` | up arrow beside down arrow, opposing vertical polygons |
| system | lsof | nodes-link | `#6cc0ff` | three dots joined by two lines, small open triangle graph |
| system | dmesg | warn-triangle | `#6cc0ff` | triangle outline, short vertical bar and dot centered inside |
| system | journal | list-lines | `#6cc0ff` | rounded rectangle with four horizontal rule lines |
| system | disks | hard-disk | `#8fd4ff` | wide rectangle, inner slot line, small corner LED dot |
| system | sensors | thermometer | `#6cc0ff` | vertical stem line with a filled bulb circle at the bottom |
| hw | picocom | serial-plug | `#ffb84d` | trapezoid connector outline with three pin dots inside |
| hw | minicom | terminal-chevron | `#ffb84d` | rounded rectangle screen, chevron polyline inside lower-left |
| hw | screen | split-panes | `#ffc266` | rectangle split by a horizontal center line into two panes |
| hw | esptool | chip-with-pins | `#ffb84d` | square with pin stubs on all sides, inner square |
| hw | esptoolpy | chip-arc | `#ffcf80` | small square chip, two concentric arcs off a top corner |
| hw | avrdude | flash-arrow | `#ffb84d` | down arrow entering an open-top square socket |
| hw | flashrom | lightning-bolt | `#ffa733` | filled zigzag lightning bolt polygon, diagonal across tile |
| hw | openocd | jtag-pins | `#ffb84d` | header rectangle, two parallel rows of four dots |
| hw | i2cdetect | dot-grid | `#ffb84d` | three-by-three grid of small filled dots |
| hw | candump | bus-taps | `#ffb84d` | horizontal bus line, two short stubs down to node dots |
| hw | cansniffer | magnifier-wave | `#ffc266` | magnifier circle + handle, small zigzag wave inside lens |
| hw | sigrok | logic-trace | `#ffb84d` | square-wave step polyline running across the tile |
| files | ranger | columns-three | `#ffd166` | rectangle split by two vertical lines into three columns |
| files | nnn | folder | `#ffd166` | classic folder polygon with a top tab, single fill |
| files | mc | panes-two | `#ffd166` | rectangle split by a vertical center line into two panes |
| files | ncdu | pie-slice | `#ffd166` | circle outline with one filled quarter wedge |
| files | bat | page-corner | `#ffd166` | page rectangle, folded top-right corner, two short lines |
| files | hexyl | hex-grid | `#ffd166` | hexagon outline with a centered filled dot |
| files | xxd | byte-grid | `#ffe08a` | two rows of four small filled squares |
| files | tree | file-tree | `#ffd166` | vertical trunk line, two right-angle branches ending in dots |

### Apps / Games / QR / Wordlists (29 tools)

| cat | tool_id | glyph | hue | draw_hint |
|---|---|---|---|---|
| apps | vim | diamond-v | `#a0ff7d` | filled diamond polygon, dim V notch cut into the top edge |
| apps | nvim | angled-arrow | `#7dffa8` | two interlocked vertical parallelograms forming an angular arrow |
| apps | nano | pencil | `#b9ff7d` | diagonal rectangle body, triangle tip, small dim eraser band |
| apps | micro | ibeam | `#8fff90` | thin vertical line, short horizontal serif bars top and bottom |
| apps | tmux | split-panes | `#a0ff7d` | rectangle, vertical divider, right half split by a horizontal line |
| apps | fzf | magnifier | `#a0ff7d` | circle lens, thick diagonal handle line, dim inner glint arc |
| apps | ranger | folder | `#a0ff7d` | folder silhouette: rectangle plus top tab polygon, dim flap line |
| apps | ipython | prompt-chevrons | `#a0ff7d` | two nested right chevrons plus a small filled square cursor |
| apps | jq | braces | `#a0ff7d` | two facing curly braces built from four arcs each |
| apps | bat | bat-wings | `#a0ff7d` | small body ellipse, two scalloped wing polygons with arc notches |
| apps | tldr | scroll | `#a0ff7d` | vertical rectangle, curl circles top and bottom, dim midline |
| games | nethack | stairs-down | `#c98cff` | descending three-step staircase, dim doorway rectangle behind |
| games | ninvaders | invader | `#90ff7d` | blocky crab alien: mirrored rectangles, antenna stubs, eye gaps |
| games | bastet | tetromino | `#ff7de0` | four squares in an S-piece arrangement, dim outline per square |
| games | nsnake | snake | `#5effc2` | thick zigzag polyline body, round head dot, tiny tongue line |
| games | g2048 | tile-2x2 | `#ffb37d` | 2x2 grid of rounded squares, one brighter filled tile |
| games | moonbuggy | buggy | `#aab4ff` | rectangle chassis, two wheel circles, dim cratered ground line |
| games | pacman4console | pac-wedge | `#ffe97d` | pieslice circle with a mouth wedge, trailing dim pellet dots |
| games | greed | coin-stack | `#ffc25e` | three stacked ellipses forming a coin pile, dim rim lines |
| games | curseofwar | flag | `#ff8a7d` | vertical pole line, triangular pennant polygon, dim base mound |
| games | cmatrix | digital-rain | `#3dff6e` | three staggered vertical dashed lines, bright head dots |
| games | sl | locomotive | `#7dd4ff` | side boiler rectangle, funnel stub, two wheels, smoke puffs |
| qr | qrencode | qr-grid | `#d0d0ff` | three corner finder squares plus scattered small dots |
| qr | zbarcam | camera | `#c2c8ff` | rounded rectangle body, big lens circle, small top bump |
| qr | zbarimg | barcode | `#dcd6ff` | row of vertical bars, alternating widths and heights |
| qr | base64 | swap-arrows | `#b8c4ff` | two stacked horizontal arrows pointing opposite directions |
| qr | xxd | hexagon | `#d8ccff` | hexagon outline with a centered dim dot |
| wordlists | rockyou | doc-lines | `#ffc27d` | page rectangle, folded corner, three dim text lines |
| wordlists | cewl | spider-web | `#ffb35e` | corner web: radiating lines joined by concentric arc segments |

### Consolidated drawer worklist

- **~142 new tool glyphs** to implement in `src/fb/icons.py`, plus **3 reused**
  (`wifi`, `eth`, `bluetooth`). The draw-hint column is the spec for each.
- **Shared across categories → one drawer each** (drawn once, tinted per use):
  `spider-web` (reconng, wapiti, cewl — the wordlists `spiderweb` is renamed to
  match), `chain-links` (dnstracer, ltrace), `ping-echo` (ping, l2ping),
  `split-panes` (screen, tmux), `folder` (nnn, ranger).
- **Same tool, two categories, deliberately different glyph** (harmless — each is
  a distinct `<cat>-<slug>` id): `bat` = `page-corner` in Files, `bat-wings` in
  Apps; `xxd` = `byte-grid` in Files, `hexagon` in QR; `cewl` = `doc-arrow` in
  Passwords, `spider-web` in Wordlists; `ranger` = `folder` in both. Keep or
  unify per taste when drawing.
- **Magnifier / crosshair / hash / folder / disk families** intentionally share a
  motif for recognizability but each member is a distinct drawer (e.g.
  `magnifier`, `magnifier-dots`, `magnifier-globe`, `magnifier-wave`,
  `globe-magnifier`, `hash-magnifier`, `search-exploit`).

### Category + chrome glyphs (drawn once each, ~14 more)

Explore-grid category tiles reuse the tool-family motifs; the ones still needed
as their own drawers, plus the settings/controls/power/netmodes chrome:

| where | glyph | draw_hint |
|---|---|---|
| cat: recon | crosshair | circle crosshair with four spokes (category tile) |
| cat: pentest | burst | explosion star-burst polygon |
| settings: sysinfo | monitor | monitor screen on a stand |
| settings: display | sun | filled disc with eight short rays |
| settings: theme | palette | rounded blob with three paint-dot holes |
| settings: vpn | shield | shield outline with a keyhole |
| settings: input | keyboard | rounded rectangle with a 4x2 key-dot grid |
| settings: screensaver | moon | crescent moon (two offset arcs) |
| controls: airplane | plane | simple plane silhouette |
| controls: volume | speaker | speaker box + two sound arcs |
| netmodes: hotspot | hotspot | dot with two broadcast arcs above |
| netmodes: share | swap-arrows | two opposing horizontal arrows (reuse) |
| netmodes: bridge | bridge | two piers joined by an arch span |
| netmodes: stop | stop | filled rounded square |
| power: reboot | reboot | circular arrow (open ring + arrowhead) |

Existing drawers already cover the rest of the chrome: `explore`, `controls`,
`settings`, `power`, `netmodes`, `getstarted`, `clock`, `jobs`, `bluetooth`,
`clipboard`, `battery`, `wifi`, `eth`.

---

## Part E — Sequencing

1. **Data migration** (no visual change): YAML files + models + loader, with the
   lossless-parity test. Green before touching icons.
2. **Icon engine**: `icon_color` on `ItemDef` + paginate; the contact-sheet
   harness; the data↔drawer contract test (still green, no drawers yet → test
   lists the glyphs to build).
3. **Draw glyphs in category batches** (Part D worklist), reviewing each batch on
   the contact sheet. Category + settings/controls chrome glyphs first (fast,
   high-visibility), then the 151 tool glyphs.
4. **Wire the surfaces** (Part C checklist), one screen per commit.
5. **Deploy + on-glass pass.** Icons at 16–28px on the real ILI9341 are the only
   proof that matters; render-to-PNG previews gate, glass confirms.

**Branch-per-unit-of-work** (user rule): the migration, the engine, and each
batch/surface are separate PRs off `origin/main`, not one long branch.

## Risks / gotchas

- **151 glyphs is the bulk of the effort.** Batches + the contact sheet keep it
  reviewable; the catalog's draw-hints make each one mechanical.
- **Legibility at 16px** (status-bar / dense lists): keep glyphs silhouette-level;
  the contact sheet renders every size so tofu-at-small shows up before glass.
- **Full-width repaint rule still applies** — icon tiles repaint through the same
  paginate path, which already blits full rows; don't add partial-width icon
  updates (fbtft wedge).
- **Keep `build_explore()`'s signature stable** so `menu.py` (Textual UI) and the
  install path keep working off the same data.
