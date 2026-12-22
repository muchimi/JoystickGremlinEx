# Bitfocus Companion Setup Guide

Use an Elgato Stream Deck button in Bitfocus Companion to trigger a GremlinEx (GEX) mapping. Companion reads the key press and release, sends them over UDP, and the GEX **OSC** device runs the mapping for the received address. The example below uses the **Gear** button on the saved Star Citizen **SC_SD** page and the matching **SC Ex** GEX profile.

## Connect the Stream Deck to Companion

1. Connect the Stream Deck over USB and launch Companion. Open its web admin from the Companion launcher. The example installation uses `http://127.0.0.1:8010`.
2. For direct USB control, exit the Elgato Stream Deck app. In Companion, open **Surfaces**, enable the Elgato Stream Deck surface integration if needed, and use **Rescan USB** if your deck is missing. [Companion Surfaces](https://companion.free/user-guide/v5.1/config/surfaces/)
3. In the deck’s surface settings, turn off **Use Last Page At Startup** and select the desired **Startup Page**. Choose **SC_SD** if you are using the example layout. If the Elgato app needs to stay open, install the Bitfocus Companion plugin from the Elgato store, enable its surface integration in Companion, and assign its button actions to physical keys in the Elgato app. [Companion setup for Elgato](https://companion.free/user-guide/v5.1/getting-started/before-you-open/#preparation)

## Connect Companion to the GEX OSC listener

1. In GEX, open **Options → Modules**, enable **OSC**, and restart GEX if you changed the setting.
2. Open **Options → OSC/MIDI**. Check **Enable OSC**, then note the **GremlinEx IP** and **Input port**. The example uses `192.168.1.95` and UDP port `8000`. Use the address displayed on your machine.
3. In Companion, open **Connections**, add **Generic: OSC**, and name the connection `osc`. Select **UDP** and enter the GEX listener values in **Target Hostname or IP** and **Target Port**. If both apps run on the same PC, match the address GEX actually listens on. Use `127.0.0.1` only if GEX is listening on loopback. Save the connection. [Bitfocus Generic OSC connection](https://bitfocus.io/connections/generic-osc)

The example also receives return messages on Companion UDP port `8001`. To reproduce that part of the setup, enable **Listen for Feedback** and set **Source Port** to `8001`. Companion’s web admin uses a separate TCP port.

![Companion Generic OSC connection with target 192.168.1.95, UDP target port 8000, and feedback source port 8001](../assets/bitfocus_companion_osc_connection.png)

## Map a Stream Deck button

[Follow the Gear button walkthrough](../use_cases_and_solutions.md#map-a-stream-deck-gear-button).

## Check where a signal stops

| What you see | What to check |
| --- | --- |
| The physical key is blank or shows a different action | Check that the deck appears as a Companion surface and is displaying the page with your Gear button. Open Companion’s **Emulator** to test the same page without the hardware. |
| GEX’s **Listen for input** captures nothing | Check Companion’s target IP, UDP port, and `osc` connection. Compare them with the address shown in the GEX listener. For a second computer, allow inbound UDP on the GEX machine’s private network. |
| The button presses but never releases | Check that **Release actions** sends float `0.0` on the same address as the press. |
| GEX sees both values but the game does nothing | Check that the profile is active in the mapped mode and that the key or chord matches the in-game binding. |

For faders, additional SC Ex mappings, and the `/switch_sc` message sent back to Companion on profile start, see the [OSC Device User Guide](../use_cases_and_solutions.md#bitfocus-companion-example).

## Design Companion pages from GEX

With the profile stopped, open **Tools → Bitfocus manager...**. The title shows the current
GEX profile. Each profile owns its drafts, published page references and feedback bindings.
**Remove from profile** removes only the local copy and bindings. Save the profile to keep changes.
The Windows credential is shared across profiles. Companion itself keeps its published pages
when you switch GEX profiles.

The manager works with any profile, including profiles with no plugins. Older Star Citizen layouts
load automatically and move to profile-level storage on the next save.
The designer connects to Companion 5.1 or 5.2 on `127.0.0.1:8010`. It uses Companion's admin page export,
import and surface subscriptions, plus the HTTP location API for feedback. The admin protocol
can change between versions. Keep the Companion admin interface local.

On Companion 5.2, enable the REST API and create a token with **read** and **connections** access
to use REST discovery and the image library. Paste it into **REST API token** in the designer.
Choose **Save token** to keep it in Windows Credential Manager for your Windows account on this PC.
The designer loads it masked the next time you open it. Edit and save again to replace it.
**Forget token** removes the stored credential. GEX falls back to the `GEX_COMPANION_TOKEN`
environment variable if set. Unsaved edits apply only to the current dialog. Clear the field
to use local admin discovery for this session. The token is never saved in profile XML.
Page exports on 5.2 use a one-time download token. GEX imports existing OSC connections by
reference and checks the connection list before publishing.

1. Select a page in **Companion pages** to open it immediately, including pages created outside GEX.
   Use **Refresh** to pick up changes made in Companion. **Browse...** lets you search by name
   or number, choose a target panel, or load a copy. You can use a layout preset while a device is offline.
   **Update Companion page** asks for confirmation, checks for changes in Companion, saves a
   backup and updates the same page number. The designer displays the backup path after saving.
   If the page has changed, reload it before editing again.
   **Load copy** opens a separate draft. **Save draft** adds it to **Profile pages**. Save the
   GEX profile to keep it. **Publish new page** leaves the source intact.
   Layered buttons retain their action sequences. The inspector edits the first step. Embedded
   and library PNGs become local files. Back up the artwork folder with the profile because
   paths are absolute. For a blank grid, select a surface and choose **New**.
2. Select a key and choose its released and pressed artwork. Use **Library** beside either image to choose Companion artwork or **…** for a local file. Enter a label, position, pixel size
   and color. Use `\n` for a line break. **Preview pressed / maximum** shows the alternate state.
   The Loupedeck Live uses Companion's logical 8 × 4 grid. The outer columns of the first three
   rows contain dial inputs. Configure the push command and the two rotation commands separately.
   Existing encoder action sequences are preserved until you replace that gesture.
3. Click **Actions...** beside a blank gesture to generate an OSC address. Confirm the proposed
   address to create the input and open its action editor. Left and right rotations get separate addresses.
   **Suggest two-way OSC** pairs the command and feedback addresses. A new push command sends
   float 1 on press and 0 on release. A newly configured dial sends 1 followed by 0 on the chosen direction's
   address. Choose a separate feedback address when a game reports actual state independently.
   The first OSC argument drives the display by default. A nonzero number, `on`, or `deployed` lights the key.
   A green outline indicates activity when no alternate image is set.
4. Click **Telemetry...** beside the feedback address to select a live value, or enter an OSC
   feedback address. Set the range and decimal places. Use a label such as `ALT {value} ft`
   or `{value}%`. Select the top-left key and set **Keys across** and **Keys down** to span
   adjacent empty keys. Click any tile to edit the whole widget.
   - Try a 2 × 2 **Gauge** or a 1 × 3 **Fader**. A fader runs horizontally when wider than tall.
     It displays the reported value. Configure press or dial commands separately for control.
     **Ring** and **Bar** are also available.
   - Try **Readout**, **7-segment** or **14-segment** across three or four keys. GEX fits
     whole characters onto each key and keeps decimal points with their digits.
5. For navigation, select a key and use **Page…** to choose a Companion page, **Back** to
   return to the previous page, or **Index** to open the profile's published navigation page.
   If there is no unique index, choose one from the page list. These shortcuts act on the
   surface where you press the key. **Save draft** keeps a local version. **Publish new page**
   appends a uniquely named GEX page. **Update Companion page** applies edits in place.
6. **Publish navigation** adds a separate page with jump keys for published layouts. Select a
   published layout and click **Show on device** to run its verified jump key. Publish another
   uniquely named navigation page after adding more layouts. Save the GEX profile after editing.
   Activate it to start feedback. Keep Companion open. GEX samples values every 125 ms and
   combines pending updates. Very short pulses can fall between samples.

### Key spacing

Select a panel model in the designer and click **Key spacing…**. GEX saves separate
horizontal and vertical gaps for each model on this computer. The settings apply to
the startup banner, multi-key images and graphical widgets. GEX draws the full image
across the grid and omits the parts behind the bezels. Text readouts still keep
characters on individual keys.

Measure the gap between **visible image edges** and divide it by the visible image
width for horizontal spacing or height for vertical spacing. Multiply by 100.
For example, a 4 mm gap between 16 mm images is 25%. Set both values to zero for
edge-to-edge tiles. **Restore Defaults** returns to the starting estimates.

Companion reports bitmap sizes and logical positions. Its grid offsets move a
surface within a group. For the physical gaps, the Stream Deck XL estimate uses
36 pixels per 96-pixel image, following the [Stream Deck tiling example](https://github.com/abcminiuser/python-elgato-streamdeck/blob/master/src/example_tileimage.py).
The Loupedeck Live estimate uses 10 pixels per 80-pixel image. Adjust these values
to match the hardware. Use **Update Companion page** or publish again to replace
static images on an existing panel.

### Startup animation

With Companion running when GEX starts, **Made with GEX on startup** displays a short wipe
on connected panels. GEX fits the banner to each surface's image keys, then returns each
group to its previous page and removes the temporary startup pages. Clear the checkbox in
the designer to disable the animation across profiles.

### Star Citizen demo

Open `sc ex - GEX Companion.xml` and choose **GEX Navigation SC** in Companion. Its first
three keys select **GEX SC_SD**, **GEX SC_LD** and **GEX SC_SD_2** on their respective groups.
The original HOME actions still return to the original home pages. The existing profile's
OSC mappings and startup behavior are preserved. GEX reads `/star-citizen/gear`,
`/star-citizen/vtol`, `/star-citizen/wings`, `/star-citizen/main-power` and related paths
directly from its telemetry hub. Enable the relevant Star Citizen telemetry
fields. Power adjustment keys show subsystem power state, not the number of allocated pips.

For another installation with the same source page names and devices, run
`python -m tools.bitfocus_star_citizen --profile "path/to/sc ex.xml"` to check inputs and extract
artwork. Add `--publish` once to append the demo pages and write a sibling profile.
The script refuses duplicate page names or an existing output profile.

### Flight controls and live instruments

Load `sc ex - GEX Flight Decks.xml` for both surfaces or `sc ex - GEX Loupedeck.xml` for
the Loupedeck alone. Enable OSC and Star Citizen telemetry, start the profile and select the
new page on the appropriate surface. **GEX Navigation Flight** has jump keys for the four layouts.
GEX leaves Companion's startup page and the original SC profiles alone.

| Page | Controls |
|---|---|
| GEX Flight XL | Speed, altitude, heading, radar altitude, vertical speed, G force, deployment indicators and power |
| GEX Systems XL | StarDeck state images, power allocation, MFD, shield distribution and flight readouts |
| GEX Flight Live | Speed, altitude and eight interactive annunciators |
| GEX Instruments Live | Radar altitude, vertical speed, heading, G force and StarDeck deployment images |

![GEX Flight XL preview with simulated readings](../assets/bitfocus_flight_xl.png)

The stock Companion Loupedeck surface module 1.0.2 treats the two narrow side displays as
full-height color faders. It does not draw text or images on them. **Show dial labels on
adjacent touch keys** adds directional captions to the outside keys of the central screen.
Edit the labels in columns 1 and 6, or leave them empty to use the dial labels in columns
0 and 7. Disable the option for a surface module that supports separate strip buttons.

![Dial captions on the Flight Live and Instruments Live touch keys](../assets/bitfocus_live_dials.png)

On either Live layout, turn the upper-left dial to adjust the speed limit. Push it or press the
first bottom key to switch layouts. The speed readout shows actual flight speed. The two
new OSC inputs, `/gex/flight/speed/down` and `/gex/flight/speed/up`, pulse buttons 23 and 24 on
the left VPC stick through **Map to Trigger**. This reuses the existing Default mode's stepped
Maestro axis, including its smoothing. Other modes can reassign those inputs, including mining
mode. The remaining left dials adjust engine power and volume. The right dials adjust shields,
weapons and MFD selection. Press the volume dial to mute or the MFD dial for communications.

**Bind a button to an action.** In the designer, enter an existing OSC address or use
**Suggest two-way OSC**. Select **Actions...** beside the press, left or right gesture.
The editor opens the matching OSC device input in the active edit mode or its nearest ancestor.
If the address is new, confirm creation of a button mapping. All controls using the same input
share its containers. Action edits affect the profile immediately, even if the page draft is discarded.

**Bind a display.** Choose **Telemetry...** beside Feedback and filter by module, label or address.
Pick an argument from any registered source, including MSFS or a user plugin. GEX reads the
latest sample directly from TelemetryHub. A missing or expired numeric value displays a dash.
Registered fields never fall back to stale OSC messages. For an ordinary OSC address, the
selected argument comes from GEX's OSC listener. Argument indexes start at zero. Use
**Decimal places** to reduce unnecessary updates. Instrument values use the source's native units.

**Show a deployment.** Choose **Annunciator**, set the label to GEAR and bind
`/star-citizen/gear`. Use `/gear_toggle` as its press command. Deployed is green, retracted
is blue, and moving is flashing amber. Unknown readings use an unlit lens. In **Button** mode,
enter a state in the preview field and choose **Set image for preview state...** to assign
separate artwork for `deploying`, `retracting`, `deployed`, `retracted` or a custom text value.
The demo uses the local StarDeck PNGs on the systems and instrument pages.

To check another installation, run `python -m tools.bitfocus_flight_decks --package "path/to/file.streamDeckPlugin"`.
The builder expects the SC Ex OSC mappings, the paired VPC wheel and both connected surfaces.
Add `--publish` once to append the layouts and save new profiles. The package is read as an
archive. No installer is executed.

### User module API

Inside any `TelemetryModule`, use the profile's shared controller. Page numbers start
at one. Rows and columns start at zero. Set a value on the leftmost key of a multi-key display.
Use the page number shown by the designer and leave automatic feedback blank for script-owned readouts.

```python
panel = self.plugin.profile.bitfocus
panel.set_button(8, 1, 3, True)       # light the gear indicator without sending a command
panel.set_button(8, 1, 3, False)
panel.set_value(12, 0, 3, 14500)      # leftmost key of the Flight XL altitude readout
panel.set_value(12, 1, 0, "deploying")  # animate the gear annunciator
panel.show_page(9)                    # requires a published navigation key
```

Indicator updates are queued while the profile runs. Call the synchronous page switch from
the Qt UI thread. The framework verifies the published page name and ID before writing.
Reordered or replaced pages require a fresh publication. The page designer handles static
artwork and live numeric changes. It does not play animated image files.
