# Touch calibration

CyberDeck HMI calibrates its resistive touchscreen inside the framebuffer UI.
On first boot it starts automatically when `/etc/cyberdeck/touch-cal.json` does
not exist. Run it later from **Settings → Display → Calibrate Touch**.

## Calibrate

1. Use the same tool you normally use on the panel: a stylus for precision or a
   finger for finger-first operation.
2. Tap and release the centre of each of the nine targets. Do not drag from one
   target to the next.
3. On the verify page, tap several positions across the screen. Each dot shows
   where the new calibration maps the press.
4. Press Back or a hardware soft key to save and return. Leaving before all nine
   targets aborts without replacing the current calibration.

The reader collects coordinates for the full duration of every press and uses
their median. This rejects the displaced first reports that are common while an
ADS7846/XPT2046 contact settles.

Nine targets are fitted with a two-dimensional affine transform. Unlike a
simple min/max fit, this corrects scale, offset, axis inversion, rotation and
cross-axis skew. The saved file also contains the legacy min/max fields so an
older image can still read it.

## Files and recovery

The active calibration is `/etc/cyberdeck/touch-cal.json`. Saving makes a copy
of the previous file at `/etc/cyberdeck/touch-cal.json.bak` before replacing it.

If a new calibration is unusable, restore the backup over SSH or serial:

```bash
sudo cp /etc/cyberdeck/touch-cal.json.bak /etc/cyberdeck/touch-cal.json
sudo systemctl restart fb-hmi
```

To force calibration on the next HMI start, move the active file aside:

```bash
sudo mv /etc/cyberdeck/touch-cal.json /etc/cyberdeck/touch-cal.json.saved
sudo systemctl restart fb-hmi
```

## Reading the result

New calibration files contain `affine`, six coefficients implementing:

```text
pixel_x = a*raw_x + b*raw_y + c
pixel_y = d*raw_x + e*raw_y + f
```

`fit_error_px.mean` and `fit_error_px.max` report how closely that transform
fits the nine calibration taps. These values measure tap consistency, not a
guarantee of accuracy everywhere on the panel.

Large or inconsistent errors often come from pressure-dependent resistive
readings, a loose panel connector, inadequate grounding or unstable touch
power. Repeating many calibration rounds cannot correct unstable hardware. Use
the verify page to decide whether a single calibration is practically usable.
