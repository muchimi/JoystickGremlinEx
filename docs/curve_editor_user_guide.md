---
title: "Joystick Response Curves and Deadzones"
description: "Adjust joystick, throttle, or pedal sensitivity in GremlinEx with response curves, deadzones, Bézier presets, and noise filtering."
---

# Joystick Response Curves and Deadzones { #curve-editor-user-guide }

Use the GremlinEx **Curve Editor** to adjust joystick response curves and deadzones. The curve controls how an axis value becomes an output value. A flatter curve near a joystick’s center makes small stick movements produce smaller changes. A one-sided curve can make a pedal or throttle easier to adjust near one end of travel.

## Choose which axis to curve

| Open the editor from | What it affects |
| --- | --- |
| The curve button on an axis input row | That input in the current profile mapping. Use it when actions should share the same shaped input. |
| **Output Curve** in **Virtual Remap** | The selected action’s virtual output. Use it to shape one destination independently. |
| The curve button on a row under **Merge Information** | That additional axis before its merge operation combines it with the running result. |

If more than one curve applies to a mapping, each can affect the resulting response. Start with one curve so you can see what it changes. [Virtual Remap output curves](actions/map_to_virtual_user_guide.md#apply-an-output-curve) · [Merge axes](actions/map_to_virtual_user_guide.md#merge-axes)

## Read the graph

**X** is the input and **Y** is the curved value, both on a normalized scale from **−1** to **+1**. A diagonal from bottom left to top right is linear. An input of **+0.5** on that line produces an output of **+0.5**. A point below the diagonal on the positive side gives a smaller positive output for the same input.

Move the axis and compare **Input** with **Curved** below the graph. Check the rest position, both ends, and several intermediate positions. **Curve values…** opens a table for inspecting sample values.

![Curve Editor showing a linear response with the graph, point controls, live values, and deadzone controls](assets/curve-editor-linear.png)

## Make a stick less sensitive near center

1. Open **Output Curve** on an Absolute Virtual Remap axis, or use the curve button on the input row.
2. In **Bézier presets**, choose **S-curve**, **Center**, and **Moderate**. Enable **Lock center at zero** and click **Apply**. The preset creates editable Bézier points.
3. Move the stick a small amount in each direction. The **Curved** value should move less than **Input** near the center while still reaching the ends of the output range.
4. Close the Curve Editor, save the profile, and test the virtual axis in Input Viewer. Try **Gentle** if the center feels too slow or **Strong** if you want finer control there.

![Curve Editor with a moderate centered Bézier curve and its control points and handles](assets/curve-editor-bezier.png)

## Edit points and handles

- Choose **Cubic Spline** to define the curve with points, **Cubic Bezier Spline** to adjust slopes with handles, or **Full Axis** to use its fixed shape and choose an **Inflection point**.
- In either spline mode, drag either endpoint horizontally or vertically, or select it and enter **X** and **Y** values. Beyond each endpoint, the output stays at its **Y** value. Set the right endpoint to **X = 0.5** and **Y = 1** to reach full output halfway from center to maximum input.
- Double-click between the endpoints to add a point. Press **Delete** to remove a selected interior point. Endpoints and locked points cannot be deleted.
- In Bézier mode, use **Smooth handles** to align tangents and **Straighten segments** to remove bending. Select a segment and use **Insert point** to split it while keeping its shape.
- Use **Mirror X** to flip the input direction or **Mirror Y** to flip the output direction. **Diagonal Symmetry** keeps corresponding edits mirrored when available. Use **Undo** or **Ctrl+Z** to step back.
- Use the curve clipboard controls to **Copy curve** or **Paste curve**. Use **Save preset** and **Load preset** to reuse curves from a file across profiles.

## Adjust deadzones and noise filtering

Use a small center deadzone if a self-centering stick drifts at rest. With **Centered** enabled, adjust the center-left and center-right limits under **Deadzone**. For example, try **−0.03** and **+0.03**, then release the stick from both directions and check that the curved value settles at zero. Configure the end limits if your hardware cannot consistently reach full travel. For pedals and throttles, set the deadzone for the end that corresponds to the physical rest position.

**Noise Filter (experimental)** smooths small variations in the input. The sample count controls the history, while window size and polynomial order control the smoothing calculation. Use an odd window size smaller than the sample count and an order smaller than the window size. After enabling the filter, check how quickly the output follows a fast movement. Use **Defaults** to restore its starting settings.

If the physical input center or full travel is incorrect before any shaping, check [Axis calibration](usage.md#axis-calibration). If the axis reaches the correct endpoints but still feels too sensitive, adjust the curve before increasing the deadzone.
