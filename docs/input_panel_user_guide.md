# Input Panel, Filters, and Pagination User Guide

The input panel lists the controls for the current device and edit mode. Select a row to edit its containers and actions in the mapping area. Use search and visibility filters to find a control, then use pagination to keep large lists manageable.

The same container controls appear in [Gated Axis condition tabs](actions/gated_axis_user_guide.md#manage-containers-on-a-condition-tab) and [overlay output mappings](obs_overlay.md#output-mappings). Copy from the container header and paste into a destination that supports the same input type and actions.

## Find and select an input

1. Select the device tab you want to edit, such as a physical joystick, **Keyboard/Mouse**, **Loopback**, or **State**. Check the edit mode before making changes.
2. Operate the hardware and watch the device’s input list or repeater highlight. Where input highlighting is enabled, GEX can select the corresponding row. Click a row to select it manually.
3. If a tab offers a search field, enter part of the input label or address. Clear the search to return to the full visible list. Device tabs offer different search fields and filters. For example, the Star Citizen tab searches telemetry labels or addresses.
4. Use **Jump to input…** beneath the list to type a name or description and select a match across the visible pages. The editor switches to that page and selects the row. This search jumps to a row without changing the list’s visibility filter.
5. Select the row and make changes in its action panel. Use [Input Viewer](usage.md#build-and-test-mappings) to check input activity when you cannot identify a control in the editor.

![Dark-mode Loopback input panel showing named inputs, the action area, and page controls](assets/input-panel-pagination-dark.png)

## Axis filtering

If an axis keeps sending small changes while your hand is still, open **Options → Filter → Joystick Axis Filter**. These settings affect joystick movement events across devices. The funnel on a device tab only changes which rows you see. [Muting](#mute-a-controller-or-individual-inputs) blocks input from the selected controls.

### How movement reaches a mapping

GEX tracks each axis separately. With **Filter DirectInput and XInput axes in DILL** enabled, the native input library processes readings before they reach GEX. If you clear the checkbox or use an older library, GEX handles filtering itself. Clearing the checkbox does not turn off filtering.

1. **Start moving.** The first reading establishes the position. For small changes, an exponential moving average gives the newest reading 25% of the weight and the previous average 75%. A brief spike has less influence than sustained movement.
2. **Move slowly.** The native filter compares the average with the last accepted position. Ordinary changes must exceed 1% of full travel and be at least 10 ms apart before the additional output checks below. Small movements can accumulate until they cross the threshold.
3. **Move quickly.** A jump of at least 1.5% of full travel from the previous raw or last accepted reading bypasses smoothing and timing limits. A quick stick deflection therefore responds immediately.
4. **Stop moving.** After about 25 ms without another reading, the filter checks the axis again. If it is stable and differs from the last output, it sends the final position. This lets a slow throttle adjustment finish between regular updates.

### Tune a noisy axis

| Setting | Default | Effect on ordinary updates |
| --- | --- | --- |
| **Delay (ms)** | 1 ms | Sets the minimum time between output events. Raising it reduces the update rate and can make movement feel less responsive. |
| **Threshold** | 0.001 | Sets the minimum change from the last output in normalized axis units. Raising it suppresses small changes and can make fine adjustments feel stepped. |

Set either value to **0** to remove that particular output check. The earlier smoothing and movement checks still apply. For example, a 1 ms delay does not guarantee a new event every millisecond.

Start with the defaults. Watch the input and mapped output in **Input Viewer** while holding the control still, moving it slowly, then sweeping it quickly. Change one setting at a time and repeat the test. If the stick drifts only around neutral, [calibrate the center and add a small deadzone](usage.md#axis-calibration). To change how much output a given deflection produces, use the [Curve Editor](curve_editor_user_guide.md).

## Hide or restore joystick inputs

Click the funnel icon (**Input Filter Options**) on the joystick tab to show **Input Filter Configuration**. Toggle individual controls, or use a shortcut to change which rows are visible.

For a hat switch, **Hats** controls the whole-hat row. Under **Buttons**, you can show or hide each [hat position](devices/joystick_gamepad_user_guide.md#map-individual-hat-positions) separately, including **Center**. By default, returning to center leaves the last direction selected. To select **Center** on return, enable **Highlight currently triggered button** and **Highlight hat center on return** in **Global Options → User Interface → Highlight Options**. This setting only changes navigation. Center mappings still run.

When highlighting a hidden position, the editor reveals its row if automatic unhiding is on. Otherwise, the editor selects the whole-hat row if it is visible.

| Shortcut | What it shows |
| --- | --- |
| **Mapped (current mode)** | Controls with mappings in the selected edit mode. |
| **Mapped (all)** | Controls with mappings across profile modes. |
| **Show All** | Every input for that device. Use this when looking for an unmapped control. |
| **Hide All** | Hides the rows so you can turn on only the ones you want. |
| **Default** and **Revert** | Restore the default filter or return to the settings you started editing. |

Use **Show** or **Hide** for axes, buttons, or hats when those controls exist on the device. On supported shortcuts, **Ctrl-click** applies the filter across devices and **Shift-click** keeps existing visible inputs while adding matches. The dialog marks mapped controls with a green dot. Use **Save as Default** if you want to reuse a device filter as its default. Click **OK** to keep your selections. Filtering changes which rows are displayed and keeps their mappings active.

![Dark-mode Input Filter Configuration showing individual joystick buttons and Mapped, Show All, and Hide All shortcuts](assets/input-filter-device-dark.png)

## Mute a controller or individual inputs

Open **Input Filter Configuration → Input muting**, or use the mute button beside a controller in **Order Devices** or **Device Information**. In **Order Devices**, the checkbox beside the name controls tab visibility. You can mute a controller while keeping its tab visible.

1. Choose **All profiles** or **This profile**. A profile override replaces the global selection for this controller only.
2. Select **Mute entire device**, or click individual axes, buttons, and hats. Blue buttons are muted. Click again to unmute. To keep just one button active, choose **Mute all inputs** and click that button. **Unmute all inputs** lets everything through, even on an automatically muted interface.
3. Click **OK** in each open dialog. Save the profile to keep a profile override. Choose **Use global settings** to remove it, or **Restore automatic** under **All profiles** to restore the device default.

If Windows exposes one controller through both APIs, GEX keeps previously hidden DirectInput copies hidden and muted so existing XInput mappings continue to work. For other confirmed pairs, GEX mutes the duplicate XInput slot. Ambiguous matches stay active. XInput settings follow the Windows slot if you change controllers.

If a controller appears to be flooding GEX, open **system.log** and search for `DILL:`. A `high input callback rate` warning includes the controller name, GUID, and counts for axes, buttons, and hats. Check the log while the controller is idle, since normal stick movement can also produce a high rate.

## Move through pages

Choose **8**, **16**, **32**, or **64** beside the page controls beneath an input list to set the number of inputs per page. Use the **First**, **Previous**, **Next**, and **Last** buttons to move through the filtered list. GEX displays navigation arrows when the list spans more than one page. **Off** shows all visible rows on one page and can make a large input list slower to render.

When an input seems missing, clear any search, choose **Show All** in the device filter, and check the edit mode and other pages. If an entire device tab is missing, check the device’s visibility or module setup. [Configure a profile](usage.md#set-up-an-m77-profile) · [Star Citizen input filters](devices/star_citizen_user_guide.md#choose-the-right-input)
