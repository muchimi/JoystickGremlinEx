# Device names

GEX now supports "friendly names" for device inputs to indicate beyond the actual axis
number or button number what it is.

In GEX this information is edited via the cog icon on joystick or gamepad inputs.

Some profiles are delivered by GEX, and custom profiles can be created and will be located in
the `device profiles` in the default profile data  folder.

You can choose any `.json` filename, such as `My flight stick.json`.
GEX matches USB devices by the `vendor_id` and `product_id` inside the file.

Use hexadecimal strings as shown below or
decimal JSON integers. Input keys are decimal GEX input IDs, including any
gaps in the device's axis numbering.

```json
{
  "vendor_id": "0x1234",
  "product_id": "0x00AB",
  "name": "Flight stick",
  "axes": {"1": "Roll", "2": "Pitch"},
  "buttons": {"1": "Trigger"}
}
```

For XInput gamepads, use `"xinput_subtype": "gamepad"` in place of both
USB fields. Older files without identifiers still work when named
`1234-00AB.json` or `XInput-Gamepad.json`.

Only matching user entries override shipped defaults. The two files can have
different names. The gear saves edits back to the matching user file. The
optional user-only `instances` object maps device GUIDs to names for individual
units such as left and right sticks. Control names are shared by model.

## Conflicts

GEX logs duplicate profiles for the same device within a folder. The standard
filename wins, followed by the first filename in alphabetical order. The log
identifies the selected and ignored files. A user override and a shipped
profile for the same device are expected and produce no warning.

If a standard filename and its contents identify different devices, GEX logs
a warning and uses the embedded identity. Rename the file to resolve the
warning. GEX skips files with incomplete or mixed identifiers or duplicate
JSON keys and logs the reason.

## Included layouts

| File | Controller |
| --- | --- |
| `044F-0404.json` | Thrustmaster HOTAS Warthog throttle |
| `044F-0407.json` | TCA Airbus quadrant, engines 1 and 2, including optional add-ons and pedals |
| `3344-80CB.json` | Left VIRPIL WarBRD with Alpha grip |
| `3344-40CB.json` | Right VIRPIL WarBRD with Alpha grip |
| `045E-028E.json` | Xbox 360 via DirectInput |
| `045E-02D1.json`, `045E-02FF.json` | Xbox One via DirectInput |
| `XInput-Gamepad.json` | XInput gamepads with separate trigger axes |

The VIRPIL examples assume the 31-button Alpha layout. Firmware profiles can
change input numbering. Use the gear to override any differences.

GEX selects the XInput layout by controller subtype across all XInput slots.
The driver currently exposes only the gamepad subtype. A name entered under
**This device only** follows the XInput slot if Windows reassigns controllers.
