# Gauge Designer User Guide

Use **Custom Gauge** to build an analog instrument for a windowed overlay, an on-screen HUD, or a Web panel. A gauge can combine PNG or SVG artwork, generated tick marks, several independently driven needles, and cover panels that mask parts of the dial.

## Add or edit a gauge

1. Stop the profile. In **Overlay/Web**, choose an output tab and select a page. Use **New Page** if that output has no pages.
2. Open **Meters → Custom Gauge** in the widget palette. Choose an example and click **Load example**, or build the gauge using **Face and artwork**, **Tick marks**, and **Needles**.
3. Check the preview, then click **Add gauge**. Move and resize it on the canvas and save the profile.
4. To make changes later, select the gauge and click **Gauge → Edit Gauge…** in the inspector. Click **Apply** to keep the changes.

![Overlay/Web editor with Custom Gauge in the Meters palette on the left and Edit Gauge in the inspector on the right.](assets/overlay-editor-workspace.png)

Use a square widget for a round dial. For a sliding bar needle, choose a [rectangular layout](#build-a-rectangular-gauge). The artwork scales with the widget, so unequal width and height stretch a circular face.

![Gauge Designer on Face and artwork, showing the example picker, package buttons, artwork rows, dial preview, and Add gauge button](assets/gauge-editor-face.png)

1. Choose a preset in the dropdown and click **Load example**.
2. **Import package…** opens a saved gauge or lets you pick a Custom Gauge from an Overlay/Web demo package. **Save package…** exports the design currently open in the dialog.
3. **Face and artwork** has separate **Browse…** and **Clear** buttons for each artwork layer.
4. The dial preview is on the right. It updates as you change the design.
5. **Preview live inputs** switches the preview to current readings when available.
6. **Add gauge** places the instrument on the page. The same button reads **Apply** when editing an existing gauge.

## Build a CPU usage gauge

1. In **Face and artwork**, set **Widget name** to `CPU Gauge`, **Dial caption** to `CPU`, and **Units** to `%`. Leave the artwork rows empty for the built-in face and bezel.
2. In **Tick marks**, set **Scale start** to `0` and **Scale end** to `100`. Set **First tick angle** to `-135°`, **Last tick angle** to `135°`, **Major divisions** to `5`, and **Minor ticks per division** to `3`. The dial has major marks at 0, 20, 40, 60, 80, and 100.
3. On **Needles**, select the first needle and open **Input and calibration**.
4. Set the needle’s **Input minimum** and **Input maximum** to `0` and `100`. Set **Angle at minimum** and **Angle at maximum** to `-135°` and `135°`. Under **Appearance**, leave both anchor coordinates at `50%` for a centered pivot.
5. Set **Fixed or fallback value** to `35` to check the needle position. Enable **Preview live inputs** to switch the preview to live readings where available. Use a fallback such as `0` if you want a missing reading to park the needle at the low end. Add the gauge, select it on the canvas, and open **Input Bindings…**. Select the first needle, choose **Game telemetry**, select **CPU utilization** from **Hardware monitoring** at `/hardware/cpu/utilization`, and set **Argument** to `1`.

Choose **Polling → Interval** in the selected gauge’s inspector to change how often it reads its inputs. The default is **500 ms**. The telemetry source still determines when fresh data is available. For a complete panel using several of these instruments, try the [Hardware Monitor example](https://raw.githubusercontent.com/muchimi/JoystickGremlinEx/develop/examples/Hardware%20Monitor.gexoverlay).

## Set the face and artwork

Use **Browse…** by each layer to select PNG or SVG artwork. **Clear** removes that layer from the design. Give all layers matching dimensions or SVG view boxes so their centers and tick positions line up.

| Layer | What it draws |
| --- | --- |
| **Face** | The background behind the ticks and needles. Leave it empty to use the built-in dark face. |
| **Tick mark plate** | Artwork over the face. Use a transparent background if the face should show through. A tick plate image replaces the generated ticks and tick labels. |
| **Bezel** | The rim over the needles. Keep the center transparent so the display remains visible. Leave it empty for the built-in bezel. |
| **Cover panels** | The top layer, above the needles and bezel. Use one transparent PNG or SVG with opaque artwork wherever you want to mask part of the dial. A single image can contain several panels. |

**Dial caption** and **Units** are drawn inside the dial. **Widget name** is the name used in the editor, in the Selection pane, and by [Python widget lookups](overlay_module_api.md#find-pages-and-widgets). Enable **Show needle names (first four)** to label up to four needles on the face.

## Build a rectangular gauge

1. In **Face and artwork**, set **Gauge layout** to **Rectangular — horizontal** or **Rectangular — vertical**. The preview and widget dimensions switch to match.
2. In **Tick marks**, set **Scale start** and **Scale end** to `0` and `100`. Set **Travel start** and **Travel end** to `10%` and `90%`. The first and last ticks and the needle endpoints share these positions. Travel is measured from the left edge on a horizontal gauge and from the bottom edge on a vertical gauge. Swap the travel values to reverse the scale.
3. In **Needles → Input and calibration**, set **Input minimum** to `0`, and **Input maximum** to `100`. Try **Fixed or fallback value** at `0`, `50`, and `100` to see the bar move across the scale.
4. Under **Appearance**, set **Bar length** and **Bar thickness** to size the marker. **Bar center Y** shifts a horizontal gauge's marker up or down. **Bar center X** shifts a vertical gauge's marker left or right. These percentages are measured from the top and left edges, respectively. Use these controls to offset multiple needles or align them with custom artwork.
5. Add the gauge and choose the live input for each needle under **Input Bindings…**. You can use the built-in marks or supply a PNG or SVG **Tick mark plate** and use the travel endpoints to line the bars up with its scale.

## Generate ticks or set custom labels

The **Tick marks** tab controls what appears on the dial. Angles start at 12 o’clock, with positive values clockwise. For example, `-90°` points left and `90°` points right.

![Tick marks tab with numbered callouts for the scale and angles, generated divisions, custom ticks, and Fill from range](assets/gauge-editor-ticks.png)

1. Set the scale values and the first and last tick angles at the top.
2. **Major divisions** and **Minor ticks per division** control the generated spacing. The screenshot has custom major ticks enabled, so **Major divisions** is dimmed.
3. **Use custom major ticks** opens the value and label editor below the checkbox.
4. **Fill from range** fills that editor with values based on the current scale.

- For evenly spaced major marks, set the scale and angle endpoints and choose **Major divisions**. This counts the spaces between marks. Use **Minor ticks per division** for the smaller marks between them.
- Enable **Use custom major ticks** for uneven spacing or text labels. **Fill from range** starts with the generated values so you can edit them. Enter one distinct number per line, within the scale range. A number by itself uses its numeric label. Use `|` followed by text for a custom label, or leave the right side empty to suppress that label.

For a scale from 0 to 100, this gives five major ticks with only three visible labels.

```text
0 | OFF
25 |
50 | HALF
75 |
100 | FULL
```

**Show major tick labels** controls whether labels appear on generated marks. On a full-circle dial, the first and last positions coincide and are drawn as a single major mark.

## Calibrate one or more needles

In **Needles**, use **Add needle** and **Remove needle** to manage the list. Select a needle and open **Appearance** to choose **Pointer**, **Blade**, **Line**, or **Altimeter**. The Altimeter style has a wider body that tapers to a point and a larger round hub.

Adjust the needle's color, length, and width. **Edge thickness** and **Center line thickness** each have a color picker. Set either thickness to `0` to hide that detail. Set **Hub diameter** to `0` to hide the hub. **Anchor X** and **Anchor Y** are percentages measured from the top-left of the gauge. A centered needle uses `50%` for each.

To use a PNG or SVG instead of a built-in shape, set **Needle type** to **Artwork** and click **Browse…**. For a dial, use artwork that points toward 12 o’clock. **Artwork size** scales the image while preserving its proportions, and **Image pivot X** and **Image pivot Y** place the rotation point within the image, measured from its left and top edges. For rectangular gauges, the image slides along the track. Gauge packages include needle artwork.

**Smooth needle movement** is checked by default. Needles ease into motion and slow down as they approach each reading. Clear the checkbox under **Gauge** in the inspector or under **Needles** in Gauge Designer to jump directly to each new reading. Set the maximum **Rotation speed** in degrees per second (default **420°/s**), or the maximum **Travel speed** for rectangular gauges as a percentage of the track per second (default **270%/s**). **Preview live inputs** lets you see the motion before applying the changes.

Add or apply the gauge, then select it on the canvas and open **Input Bindings…**. Select a needle to set its source. In Gauge Designer, **Input and calibration** sets its input limits, endpoint angles, fallback value, and wrapping behavior.

| Input source | How to set it up |
| --- | --- |
| **Fixed value** | Set **Fixed or fallback value** to the position you want. |
| **Physical axis** or **Virtual axis** | Pick a device and axis. Calibrate for the GEX axis range, normally −1 to +1. |
| **OSC** or **Telemetry** | Pick or enter the address and select its numeric argument, starting at 1. The needle uses the received value in the source’s units. |
| **Custom module** | Enter the **Published value** name supplied by the page’s Python module. See the [Backing Module API guide](overlay_module_api.md). |
| **Clock hours (0–12)**, **Clock minutes (0–60)**, or **Clock seconds (0–60)** | Use the stated input range and a 0°–360° sweep. These read the GEX computer’s local time. |

The display scale and the needle’s input range are independent. For example, to display RPM in thousands, label the face from 0 to 8, set **Units** to `RPM × 1000`, and calibrate the needle for 0 to 8000 RPM. Match the needle’s endpoint angles to the tick sweep.

With **Repeat around the dial** off, values beyond the input endpoints park at the nearest endpoint. Turn it on for a repeating hand such as an altimeter needle. Multiple needles can share one source and use different input ranges, or use separate sources such as one RPM value per engine.

### Fuel gauge with an off-center needle

This fuel gauge puts the pivot near the bottom so the needle sweeps from **E** on the left to **F** on the right. Use a square gauge and a single needle. In **Needles → Appearance**, select **Pointer**. Enter the settings below in **Input and calibration**. Set the source to **Fixed value** in **Input Bindings…** after adding the gauge.

![Fuel gauge in the Needles tab, with callouts for the off-center anchor coordinates, sweep angles, and the resulting preview at half full](assets/gauge-editor-fuel.png)

1. **Anchor X** and **Anchor Y** place the pivot near the bottom of the gauge.
2. **Angle at minimum** and **Angle at maximum** set the sweep from empty to full.
3. The preview shows the needle at half full, pointing up from the lower pivot.

| Setting | Value |
| --- | --- |
| **Anchor X** and **Anchor Y** | `50%` and `80%` |
| **Needle length** and **Needle width** | `95%` and `5` |
| **Input minimum** and **Input maximum** | `0` and `100` |
| **Angle at minimum** and **Angle at maximum** | `-50°` and `50°` |
| **Fixed or fallback value** | `50` |
| **Repeat around the dial** | Off |

Generated ticks always use the center of the gauge. To align the marks with an off-center needle, save the following as `fuel-ticks.svg` and select it as the **Tick mark plate** in **Face and artwork**. The plate uses the same pivot as the needle at (100, 160) in a 200 × 200 image.

```svg
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">
  <g transform="translate(100 160)" stroke="#e9eef2" stroke-width="2">
    <path d="M0 -88V-96" transform="rotate(-50)"/>
    <path d="M0 -91V-96" transform="rotate(-25)"/>
    <path d="M0 -88V-96"/>
    <path d="M0 -91V-96" transform="rotate(25)"/>
    <path d="M0 -88V-96" transform="rotate(50)"/>
  </g>
  <g fill="#e9eef2" font-family="sans-serif" font-size="12" text-anchor="middle">
    <text x="27" y="90">E</text>
    <text x="100" y="58">½</text>
    <text x="173" y="90">F</text>
  </g>
</svg>
```

Set **Fixed or fallback value** to `0`, `50`, and `100` in turn to check that the needle points to empty, half, and full. Then choose the live input source and match the needle’s input range to the units it supplies.

For a different mounting edge, use the corresponding anchors and angles below. Rotate the tick artwork by the listed amount around the **center of the plate** (100, 100), and keep the label text upright at its new positions. The anchors are inset to leave room for the pivot and needle tail.

| Pivot near | Anchor X | Anchor Y | Angle at minimum | Angle at maximum | Plate rotation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bottom | 50% | 80% | −50° | 50° | 0° |
| Left | 20% | 50% | 40° | 140° | 90° |
| Right | 80% | 50% | −140° | −40° | −90° |
| Top | 50% | 20% | 130° | 230° | 180° |

### Dual-tank aviation fuel gauge

Choose **Dual-tank aviation fuel gauge** and click **Load example**. Two needles sweep from **E** at the bottom to **F** at the top, each on its own side. The **Tick mark plate** holds the red, yellow, black, and green scales. The **Cover panels** image places the vertically lettered **LEFT** and **RIGHT** half-circle plates above the needle pivots.

![Dual-tank aviation fuel gauge with mirrored colored scales, two needles, and vertical LEFT and RIGHT cover panels](assets/gauge-dual-tank-fuel.png)

| Needle | OSC input | Pivot | Empty → full |
| --- | --- | --- | --- |
| Left tank | `/gauge/fuel/left` | X `42%`, Y `50%` | `-145°` to `-35°` |
| Right tank | `/gauge/fuel/right` | X `58%`, Y `50%` | `145°` to `35°` |

Both inputs use the first OSC argument and expect a percentage from 0 to 100. The example previews the left tank at 78% and the right tank at 24%. To test the wiring, enable **Preview live inputs** and change one address value at a time. Only its corresponding needle should move. The color bands illustrate the design and can be edited in the SVG tick plate to match your input ranges.

## Built-in examples

Select a preset at the top of the designer and click **Load example**. Loading another example replaces the design currently open in the dialog.

| Examples | What to try |
| --- | --- |
| **Analog clock** | Three hands driven by the local clock. Enable **Preview live inputs** to see the current time. |
| **Piston aircraft airspeed**, **Turboprop airspeed** | Different airspeed scales in knots. |
| **Cessna 172-style RPM**, **Twin-engine RPM**, **Four-engine RPM** | One, two, or four needles. The multi-engine versions use separate inputs for each engine. |
| **Cessna 172-style vertical speed** | Positive and negative climb rates, with zero at the left and custom tick labels. |
| **Altimeter** | Several hands share one altitude input and wrap at different intervals. |
| **Car speedometer**, **Car tachometer** | MPH and RPM × 1000, respectively. |
| **Temperature gauge**, **VU meter** | A temperature scale that includes negative values and a short-sweep audio-style scale. |
| **Dual-tank aviation fuel gauge** | Independent left and right tank needles, colored scales, and vertically lettered cover panels. |

The non-clock examples ship with demonstration OSC addresses such as `/gauge/vertical-speed` and `/gauge/car/rpm`. They use sample fallback values until you send data to those addresses or bind the needles to your simulator, telemetry, or controller.

## Share a gauge

Click **Save package…** in the Gauge Designer to save a single gauge as a `.gexgauge` file. The package includes its design, needle bindings, and supported local artwork. On another installation, open the Gauge Designer and click **Import package…**. Review device assignments if prompted, check the artwork and input sources, and click **Add gauge** or **Apply**.

To start from a gauge in a bundled demo like **Cessna 172 Cockpit** or **Hardware Monitor**, choose its `.gexoverlay` file under **Import package…** and select the gauge by page and name. A needle with a **Custom module** input uses its fallback value until the destination page's backing module publishes that input. To edit gauges in the standalone **Overlay Demo** profile, open the profile, select the gauge on its page, and click **Edit Gauge…**.

Use an [Overlay/Web package](obs_overlay.md#share-an-overlay-package) to share whole pages instead. Python files for **Custom module** inputs are assigned separately on the page.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The needle rests on the fallback value | Enable **Preview live inputs** in the dialog, check the source and argument, and confirm the provider is publishing the reading. A **Custom module** value needs an active profile and the module assigned to the page. |
| The needle moves but points to the wrong marks | Check the input units, input endpoints, and needle angles against the dial scale and tick angles. |
| Generated ticks are missing | Clear the **Tick mark plate** image, or check **Show major tick labels** if only the text is missing. |
| Needles are behind the artwork | Use a transparent center in the **Bezel** image. |
| A custom tick list won’t apply | Use unique numeric values between the two scale endpoints and include at least one tick. |
