# Bitfocus Companion Setup Guide

Install **Bitfocus Companion 5.2 or later on the GEX computer** to use the built-in page editor. GEX checks the installed Windows executable before enabling **Tools → Bitfocus manager…**. This is the recommended route for Stream Deck, Loupedeck Live and other Companion-supported button panels.

[Set up Companion](#install-companion-and-create-an-api-key) · [Enable TCP](#enable-tcp-for-show-on-device) · [Device aliases](#device-aliases) · [Connect OSC](#connect-companion-to-the-gex-osc-listener) · [Manage pages](#design-companion-pages-from-gex) · [Internal OSC commands](#internal-osc-commands) · [Build a working flight panel](#build-a-flight-panel) · [Backing module API](#change-a-key-image-from-a-backing-module)

## How GEX and Companion exchange data

![GEX Bitfocus manager publishes pages to Companion. Companion sends key and dial events to GEX and displays feedback on Stream Deck, Loupedeck Live and other supported panels.](../assets/gremlinex-bitfocus.png)

[Open the full-size diagram](../assets/gremlinex-bitfocus.png) · [Compare the two Stream Deck connections](../streamdeck.md#how-stream-deck-works-with-gex)

Use **Tools → Bitfocus manager…** to [design and publish a page](#design-companion-pages-from-gex) for the selected surface. A button press or dial turn travels from the panel through Companion to the GEX OSC listener. With the profile active, GEX reads telemetry or OSC values and updates key text and graphics through Companion’s HTTP location API. Companion sends the changes to the panel displaying that page. The same workflow applies to a Loupedeck Live or another supported panel with the controls available on that model.

## Install Companion and create an API key

1. Install [Bitfocus Companion for Windows](https://bitfocus.io/companion) and launch it. Open its admin interface from the launcher. The GEX editor connects to `http://127.0.0.1:8010` on the same PC. Configure Companion’s web interface to use port **8010** and keep admin access local.
2. If the admin page prompts for an **Admin UI Password**, enter the password configured for that installation. The GEX **REST API token** field takes a separate API key.
3. In Companion admin, open **Settings → Protocols → REST API**. Enable the REST API. Choose **+ (Add API key)**, name it **GremlinEx** and select **read** and **connections**. Copy the key when it appears. Companion displays the full value only once. [Companion API key instructions](https://companion.free/user-guide/v5.1/remote-control/rest-api/authentication/)
4. In GEX, stop the profile and open **Tools → Bitfocus manager… → Devices & settings…**. Paste the key into **REST API token**, click **Save token**, then **Refresh**. Check the connected panel count below the table. A count of zero means Companion has no detected surfaces yet.
5. **Save token** uses Windows Credential Manager for your account. **Forget token** removes the saved copy from GEX. To revoke a lost key, delete it in Companion and generate a replacement. Keep credentials out of profiles and backing modules.

The token enables REST discovery and access to Companion’s image library. Basic page editing can use local admin discovery without a token. The manager can also read `GEX_COMPANION_TOKEN`. An unsaved token applies only to the current editor session.

## Enable TCP for Show on device

**Show on device** requires Companion’s TCP listener to switch a connected panel directly to a live page outside the GEX profile. Editing, saving and publishing pages work without TCP control. Profile-managed GEX pages use their published navigation keys.

1. In Companion admin, open **Settings → Protocols → TCP** and enable **TCP Raw Socket**.
2. Leave **Listen Port** at `16759` or keep your existing port. GEX reads this setting from Companion and connects to `127.0.0.1`. Leave **Deprecated TCP API** off.
3. After connecting your panel, open **Tools → Bitfocus manager…** in GEX. Click **Refresh**, choose a connected device and a live page in **Browse…**, then click **Show on device**. The panel should switch to the saved page.

TCP control is separate from the web admin port (`8010`) and the [OSC connection](#connect-companion-to-the-gex-osc-listener). Keep **Generic OSC** set to **UDP** for button presses and dial turns.

## Connect the Stream Deck to Companion

1. Connect the Stream Deck over USB and launch Companion. Open its web admin from the Companion launcher. The example installation uses `http://127.0.0.1:8010`.
2. For direct USB control, exit the Elgato Stream Deck app. In Companion, open **Surfaces**, enable the Elgato Stream Deck surface integration if needed, and use **Rescan USB** if your deck is missing. [Companion Surfaces](https://companion.free/user-guide/v5.1/config/surfaces/)
3. In the deck’s surface settings, turn off **Use Last Page At Startup** and select the desired **Startup Page**. Choose **SC_SD** if you are using the example layout. If the Elgato app needs to stay open, install the Bitfocus Companion plugin from the Elgato store, enable its surface integration in Companion, and assign its button actions to physical keys in the Elgato app. [Companion setup for Elgato](https://companion.free/user-guide/v5.1/getting-started/before-you-open/#preparation)

## Device aliases

Open **Tools → Bitfocus manager… → Devices & settings…** with the profile stopped. Click **Refresh** after connecting a panel. The table lists the model and Companion name of each connected device. Hover over a row’s status to check the Companion device ID when two devices look alike.

![Bitfocus device settings with the API token field, SD, SDXL and LD aliases, key spacing, banner and profile controls](../assets/bitfocus-device-settings.png)

1. Each device can have one **Alias**. Enter a name in its row. For example, use `SDXL` for the pilot’s Stream Deck XL, `SDLIVE` for a second Stream Deck and `LD` for the Loupedeck Live.
2. Click **Save aliases**. Each alias must be unique, ignoring case, and cannot reuse another device’s Companion name. GEX keeps aliases on this PC across profiles. Saved devices remain listed while offline. Clear an alias and save to release the name.
3. Back in the designer, select a published page and copy **OSC selection**. For example, `/gex/bitfocus/select/SDXL/GEX%20Flight%20XL` opens **GEX Flight XL** on **SDXL**. The [internal OSC command list](#internal-osc-commands) also shows how to send two strings.

The **Device** row in the designer shows the alias when one is set. The page browser, key editor and startup settings use the same name. Leave the alias blank to use the Companion name. Entries marked **(layout only)** are model templates for designing without a connected device.

Aliases leave Companion’s display names unchanged. Existing commands using those names still work when the name identifies a single surface group. Companion switches all devices in a group together. Assign separate groups in Companion if you need independent navigation.

Use **Display model → Key spacing…** and **Made with GEX on startup** for local display preferences. Under **Current profile**, select a surface group and its startup page, or choose **Keep current page**. Publish navigation for those pages before activating the profile. The **Profile backing module** controls also live here. Save the GEX profile to retain the startup page and module. **Save token** and **Save aliases** are separate from the profile save.

## Connect Companion to the GEX OSC listener

1. In GEX, open **Options → Modules**, enable **OSC**, and restart GEX if you changed the setting.
2. Open **Options → OSC/MIDI**. Check **Enable OSC**, then note the **GremlinEx IP** and **Input port**. The example uses `192.168.1.95` and UDP port `8000`. Use the address displayed on your machine.
3. In Companion, open **Connections**, add **Generic: OSC**, and name the connection `osc`. Select **UDP** and enter the GEX listener values in **Target Hostname or IP** and **Target Port**. If both apps run on the same PC, match the address GEX actually listens on. Use `127.0.0.1` only if GEX is listening on loopback. Save the connection. [Bitfocus Generic OSC connection](https://bitfocus.io/connections/generic-osc)

The editor sends live key artwork through the HTTP location API. Only configure this optional OSC return path if your profile sends OSC messages back to Companion. The SC Ex example receives return messages on Companion UDP port `8001`. To reproduce that part of the setup, enable **Listen for Feedback** and set **Source Port** to `8001`. Companion’s web admin uses a separate TCP port.

![Companion Generic OSC connection with target 192.168.1.95, UDP target port 8000, and feedback source port 8001](../assets/bitfocus_companion_osc_connection.png)

## Map a Stream Deck button

[Build a Flight panel in GEX](#build-a-flight-panel), or [configure the Gear button manually in Companion](../use_cases_and_solutions.md#map-a-stream-deck-gear-button).

## Check where a signal stops

| What you see | What to check |
| --- | --- |
| **Bitfocus manager…** is disabled | Install Companion 5.2 or later locally, reopen the Tools menu and check that Windows lists Companion as installed. |
| **Refresh** fails | Check that the Companion admin page opens on port 8010. For REST errors, check the key and its **read** and **connections** scopes. |
| **Show on device** asks for TCP control | [Enable TCP Raw Socket](#enable-tcp-for-show-on-device) in Companion, then retry with a connected device selected. |
| A callback shows **Unavailable** | Review and reselect the local Python file, then choose a function under **Update callback**. Save the profile and restart it. |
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
The **Page** selector lists numbered Companion pages, saved drafts and profile pages that are unavailable in Companion. A page linked to the profile appears only once when connected. Select its numbered entry to edit it in place. For a new layout, choose the target surface and OSC connection, then click **New** and give the page a unique name.

1. Select a page in the **Page** list to open it immediately, including pages created outside GEX.
   Use **Refresh** to pick up changes made in Companion. **Browse...** lets you search by name
   or number, choose a target panel, or load a copy. You can use a layout preset while a device is offline.
   Click **Save to device** or press **Ctrl+S** to apply edits to the existing page. GEX asks for confirmation, checks for changes in Companion, saves a
   backup and updates the same page number. Devices already showing that page refresh through Companion. The designer displays the backup path after saving.
   If the page has changed, reload it before editing again.
   To display a live page outside the profile, select a connected device in **Browse…** and
   [enable TCP control](#enable-tcp-for-show-on-device) in Companion. **Show on device** switches to the saved page without
   publishing your edits. You can edit and update pages with TCP control disabled.
   **Load copy** opens a separate draft. **Save draft** adds it to the **Page** list. Save the
   GEX profile to keep it. **Publish as copy** creates a separate page with a new name.
   Layered buttons retain their action sequences. The inspector edits the first step. Embedded
   and library PNGs become local files. Back up the artwork folder with the profile because
   paths are absolute. For a blank grid, select a surface and choose **New**.
   Drag a button or dial to an empty key to move it, or onto another control to swap them.
   Hold **Ctrl** when dropping to copy instead. The dashed outline marks the destination.
   Multi-key controls move together. GEX rejects a drop if either control would overlap
   another key or extend past the panel. Press **Ctrl+S** to send the changes to Companion.

   To duplicate a button or dial across pages, select it and click **Copy key**. Select the destination
   on this page or another page in the same editor and click **Paste key**. With the grid
   focused, use **Ctrl+C** and **Ctrl+V**. For a multi-key control, choose the upper-left
   destination key. GEX asks before replacing a control and leaves overlapping neighbors intact.
2. Select a key and choose its released and pressed artwork. Use **Library** beside either image to choose Companion artwork or **…** for a local file. Enter a label, position, pixel size
   and color. Use `\n` for a line break. **Preview pressed / maximum** shows the alternate state.
   Use the copy and paste icons beside **Released**, **Pressed**, or the preview state controls
   to reuse just one image. You can paste it into a different state or page without changing
   the destination key’s label, actions, feedback or other artwork.
   The Loupedeck Live uses Companion's logical 8 × 4 grid. The outer columns of the first three
   rows contain dial inputs. Configure the push command and the two rotation commands separately.
   Existing encoder action sequences are preserved until you replace that gesture.
3. Click **Mappings…** beside a blank press or rotation gesture. GEX creates a unique address,
   opens the mapping editor and pairs the key with its feedback automatically. Assign the actions,
   click **Done**, press **Ctrl+S**, then save your GEX profile. Each direction gets
   its own address. Existing feedback sources stay in place. GEX asks before replacing a native action.
   You can edit the generated address later. Copied keys share the original mapping until you
   assign a different address. **Suggest two-way OSC** also pairs a manually entered press
   address with feedback. A new push command sends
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
   surface where you press the key. **Save draft** keeps a local version. **Publish to device**
   appends a uniquely named GEX page. **Save to device** applies edits in place.
6. **Publish navigation** adds a separate page with jump keys for published layouts and a Back key for each surface group. Select a
   published layout and click **Show on device** to run its verified jump key. Publish another
   uniquely named navigation page after adding more layouts. Save the GEX profile after editing.
   Activate it to start feedback. Keep Companion open. GEX samples values every 125 ms and
   combines pending updates. Very short pulses can fall between samples.

## Internal OSC commands

Use **Map to OSC** on a joystick button, keyboard key or other GEX input to change the panel shown by Companion. The profile must be running. These commands use GEX’s internal OSC loopback. External UDP messages do not invoke them.

1. In **Tools → Bitfocus manager…**, publish your layouts to their intended surfaces. Note the Companion page numbers in the **Page** list. Drafts have no page number.
2. Click **Publish navigation** and give the navigation page a unique name. If you published one before Back support was added, publish a new one. GEX checks each navigation key against the live Companion page before pressing it. Save the GEX profile.
3. Enable OSC in [Options → OSC/MIDI](osc_device_user_guide.md#connect-the-sender-to-gex). In **Map to OSC**, set **Target IP** to the exact **GremlinEx IP** and **Target Port** to the GEX **Input port** (usually `8000`). Matching both values keeps the command inside GEX. Leave **Parameter 2** disabled unless you are sending two names with **Map to OSC Ex**.
4. Enable **Parameter 1**. Set **Press Value** as shown below and **Release Value** to `0`. Keep both values enabled so a release sends an explicit zero. GEX ignores the zero.

| Command | Press value | Result |
|---|---|---|
| `/gex/bitfocus/select` | Integer page number, e.g. `12` | Show page 12 on its assigned surface. **Map to OSC Ex** can also send the full page name as text, e.g. `GEX Flight XL`. Names must be unique and matching ignores case. |
| `/gex/bitfocus/select` | Two strings, device alias or name first and panel name second | Show the named page on the specified connected device. For example, send `SDXL` and `GEX Flight XL` as separate arguments. |
| `/gex/bitfocus/select/SDXL/GEX%20Flight%20XL` | `1` | Select the same device and page with standard **Map to OSC**. Copy this address from **OSC selection**. |
| `/gex/bitfocus/select/12` | `1` | Show page 12 using a normal button value. Replace `12` with the published page number. |
| `/gex/bitfocus/previous` | `1` | Go back on the last surface successfully navigated by these commands, or the only published surface group if there is just one. |
| `/gex/bitfocus/previous/12` | `1` | Go back on the surface assigned to page 12, even if another page is currently visible. |

### Select a device and panel by name

In **Tools → Bitfocus manager…**, click **Refresh**, then select a published layout in the **Page** list. The read-only **OSC selection** field below the page name shows the command. Click the copy icon beside the field to copy the entire address or select text in the field and press **Ctrl+C**. Paste the address into **Map to OSC** and send `1` on press and `0` on release. The copied address encodes spaces as `%20` and slashes as `%2F`. Use it as copied.

If the assigned device is offline or its name matches multiple groups, the field shows the numbered command instead. Hover over the field for details. Drafts have no selection command until you publish them. Unsaved edits do not change the published command.

For **Map to OSC Ex**, enter `/gex/bitfocus/select`, enable execution on press only and add two **Fixed Value** string arguments. Use plain text without quotes or percent encoding.

| Argument | Example | Where to find it |
|---|---|---|
| 1 — Device | `SDXL` | The [alias](#device-aliases) or the original Companion name shown in **Devices & settings…**. |
| 2 — Panel | `GEX Flight XL` | The full published page name, including **GEX**. Omit the page number. |

GEX matches names without regard to case. The device must identify one connected Companion surface group and the page must be published for that group in the active profile. Devices in the same group switch together. A missing or ambiguous match leaves the displays unchanged and writes a warning to the GEX log. If you change the alias or page name used in a command, copy the updated address into your mapping. A successful selection also sets the surface used by `/gex/bitfocus/previous`.

### Return to the previous panel

**Example** — Suppose Flight XL is page 12 and Systems XL is page 13. With Flight visible, map one HOTAS button to `/gex/bitfocus/select/13` and another to `/gex/bitfocus/previous`. Press the first to open Systems, then the second to return to Flight. Back uses Companion’s page history, so it also follows page changes made on the hardware. It does not subtract one from the page number.

With multiple surface groups, use the numbered Previous command before the first selection to identify the intended device. If nothing changes, check **Show on device**, verify the page number and surface, and look for **Companion OSC navigation** in the GEX log. Republish navigation after adding pages or changing assignments.

## Exchange panels with .gexbitfocus files

[Download the Flight panel](../examples/Flight.gexbitfocus) to try the gear indicator and speed readout below. The file includes four gear images and the [commented Python module](../examples/bitfocus_panel_feedback.py). Open it directly in GEX. There is no need to unzip it.

### Try the included Star Citizen panels

Open **Tools → Bitfocus manager… → Import…**. The file picker opens the installed examples folder at `_internal/examples/plugins/starcitizen`. In a source checkout, use `plugins/starcitizen/panels`.

| Package | Pages | What to try |
|---|---|---|
| `SC Stream Deck.gexbitfocus` | Flight | Cycle the gear and watch the state image. The Python callback converts speed to km/h. |
| `SC Stream Deck XL.gexbitfocus` | Flight XL, Systems XL, SC_SD, SC_SD_2 | Check the flight instruments, power controls, shield commands and targeting keys. |
| `SC Loupedeck Live.gexbitfocus` | Flight Live, Instruments Live, SC_LD | Try the side dials, touch keys, telemetry readouts and deployment indicators. |

Click **Refresh** first if you just connected a device. GEX checks each compatible page and suggests a device in the **Local device** column. A smaller button grid can fit a larger grid when all occupied keys and spans fit. Loupedeck Live and Stream Deck + layouts require their own dial and touch arrangements. A page with **No compatible device connected** stays unchecked. You can check it for offline editing. With no surfaces connected, all layouts open as offline drafts.

The demos leave fixed page jumps unassigned because Companion assigns page numbers locally. Publish the layouts first, then reopen each source under the **Page** list. Select the page key, use **Page…** beside **Go to page** to pick its destination, and choose **Save to device**. The original SC home keys use **Back**. On SC_LD the speed dial uses the Companion custom variable `speed_axis` with an initial value of `0`. The Flight Live and Instruments Live dials use separate OSC commands instead.

### Export one or more panels

1. Stop the profile and open **Tools → Bitfocus manager…**. To include several pages from Companion, open each one and use **Save draft** to keep a separate copy in the profile.
2. Click **Export…** on the **Page** toolbar. The current layout is checked, including edits you have yet to save. Check other pages or choose **Select all**.
3. Review the module shown in the dialog. The entire attached Python file goes into the package, even when only one page uses it. Check the source and native button actions for private data before sharing. Click **Export**, choose a filename and save.

The package carries panel dimensions, button spans, styles, released and pressed images, named state artwork, page variables, native button actions, OSC addresses, feedback settings and callback names. Shared images are stored once. If artwork is missing, restore it or clear its assignment before exporting.

### Import into another profile

Each panel can go to a different device. For example, if you have two Stream Deck XLs, assign **GEX Flight XL** to `SDXL` and **GEX Systems XL** to `AUX`. The dropdown shows your [local aliases](#device-aliases) or the Companion name when no alias is set.

![Importing Star Citizen panels with Flight XL assigned to SDXL and Systems XL assigned to AUX](../assets/bitfocus-import-devices.png)

1. Choose **Import…**, open the `.gexbitfocus` file and check the pages you want. For each row, choose a compatible **Local device** or **Layout only (offline)** to leave it unassigned. Click **Import**. GEX adds drafts and numbers duplicate names. Existing pages stay in place. You can preview the drafts offline.
2. Open **Devices & settings…**. If **Review module** appears, open the file shown under **Profile backing module** in a text editor. If you trust it, click **Browse…**, select that file and approve it. Importing a package never runs Python. A profile shares one module across all pages. For a different module, use a separate profile to keep the current callbacks intact.
3. Check the **Device** row and select your local OSC connection. Review native Companion actions and **Go to page** numbers, especially if the destination pages moved. For the Flight example, use **Mappings…** beside `/gear_toggle` to [map the gear command](#capture-a-press-and-release). Enable Star Citizen telemetry to drive the displays.
4. Save the GEX profile to keep the drafts. When ready, choose **Publish to device** for each layout, set any startup page and save the profile again.

GEX copies the selected artwork and module into its local Companion folder. You can move the exchange file afterward. Device aliases, Companion credentials, installed connections, startup assignments, game plugins and the profile’s OSC action mappings stay local. If custom Python imports other libraries or reads additional files, install those dependencies separately.

## Build a Flight panel

This example uses a Stream Deck with five columns. The first key sends the landing gear command and displays its confirmed state. The next three keys show speed. The last key labels the units. The same approach works on a Loupedeck touch grid or another supported surface with enough free keys.

![GEX Bitfocus manager showing the Flight page, its OSC selection command and copy icon, and the GEAR key feedback settings](../assets/bitfocus-callback-editor.png)

### Capture a press and release

1. Enable [Star Citizen telemetry](star_citizen_user_guide.md#enable-telemetry-in-star-citizen-50) for live feedback. Select the intended GEX edit mode. Open **Tools → Bitfocus manager…**, choose the surface and the `osc` connection, click **New**, and name the page **Flight**.
2. Select the top-left key **0,0**. Choose **Display → Button**, enter **GEAR** under **Label**, and put `/gear_toggle` in **Press / release**. Click **Mappings…** next to it. If the address already exists, GEX opens its existing mappings. Check them before adding another action.
3. Add a **Basic** container and **Map to Keyboard/Mouse Ex**. For the SC Ex example, use **N**, **Pulse**, **125 ms**, on press only. Use your actual game binding. Close the action editor. These mappings belong to the GEX profile even if you later discard the page draft.
4. Choose **Publish to device** and save the GEX profile. Select the published page on the surface or in Companion’s **Emulator**. Companion sends float `1.0` to `/gear_toggle` on press and `0.0` on release.
5. To capture a key already configured in Companion, open **OSC → Add → Listen for input** with the profile stopped and press it. Check **Cmd**, **Message only**, **Button** and argument **0**. Leave **Trigger on message** off so the release resets the button. Cancel the new input if the mapping already exists.

![OSC input mapper showing the address field and Listen control](../assets/osc-input-mapper.png)

### Show a telemetry value

1. Reopen **Flight** from the **Page** list. Select **0,1**, choose **Readout**, and set **Keys across** to **3**. Leave the next two positions empty before expanding the readout.
2. Click **Telemetry…** beside **Feedback**. Choose `/star-citizen/vehicle/flight/instruments/speed`, **Argument index** **0**, **Decimal places** **0**, and **Update callback → Direct feedback**. Use `{value}` for the label. Put **m/s** on **0,4**.
3. To light the GEAR key without Python, select **0,0**, choose **Annunciator**, set **Feedback** to `/star-citizen/gear` and keep **Direct feedback**. The key tracks the aircraft even if a joystick operates the gear.
4. Choose **Save to device**, confirm the backup and save the profile. Activate it with Companion open. Test a gear cycle and vary speed. If the ship reports 100 m/s, the readout shows **100**. A missing speed sample displays a dash.

### Change a key image from a backing module

[Download the commented Bitfocus module](../examples/bitfocus_panel_feedback.py) · [Download the four gear images](../examples/bitfocus_gear_images.zip)

The Bitfocus module belongs to the **GEX profile**. It can serve keys on several published pages. It runs independently of the Star Citizen plugin’s own [telemetry module](star_citizen_module_api.md), so the same profile can also use voice cues.

1. Save the Python file and extract the artwork into a permanent folder. Stop the profile. In **Tools → Bitfocus manager… → Devices & settings…**, use **Browse…** next to **Profile backing module**. Review the Python source and approve the file. The editor lists callback names without executing the file. GEX runs the approved code at profile start.
2. Open the published Flight page. Select **0,0** and set **Display** back to **Button**. Clear **Label** because the sample images include text. Keep `/gear_toggle` as **Press / release** and `/star-citizen/gear` as **Feedback**. Choose **Update callback → gear_image**.
3. In the preview field below the grid, type `up`. Click **Set image for preview state…** and select `up.svg`. Repeat for `moving`, `down` and `unknown` using the matching files. Preview accepts the **returned state name**. It does not run the callback.
4. Select **0,1** and choose **speed_kmh** in **Update callback**. Keep the same speed address and change the units key to **km/h**. Update the Companion page, save the GEX profile and activate it. The same 100 m/s sample now displays **360**.
5. Lower the gear and watch the image change from **UP** through **MOVING** to **DOWN**. Raise it using another control. The key should follow the reported position. Loss of gear telemetry selects **NO DATA**.

![Four example key images for gear up, moving, down and no data](../assets/bitfocus-gear-states.png)

### Bitfocus callback API

Define a public Python function taking one value. **Feedback** selects the telemetry or OSC address. **Argument index** selects the value passed to the function. GEX samples about every 125 ms and calls the function on the first sample and when the input changes. Missing data arrives as `None`. Keep callbacks short because they run on the UI thread.

```python
def gear_image(value):
    return {"deployed": "down", "retracted": "up",
            "deploying": "moving", "retracting": "moving"}.get(value, "unknown")


def speed_kmh(value):
    return None if value is None else value * 3.6
```

| Return value | Result |
| --- | --- |
| A state name such as `"down"` | A **Button** uses the matching preview image. |
| A number | A display formats the result using **Decimal places** after conversion. |
| `None` | A numeric readout shows a dash. |
| `("warning", 385)` | A **Button** uses the warning image and substitutes **385** for `{value}` in its label. |

To try both outputs on one key, choose **Button**, set **Label** to `{value}`, bind speed and select **speed_image_and_value**. Assign background images for `normal`, `warning` and `unknown`. The sample switches to warning at 360 km/h. Changing the display never fires the press action.

Choose **Direct feedback** to bypass a callback. **Detach** clears the profile’s module path. Existing callback selections remain visible as unavailable until you select another function or restore direct feedback. After editing the Python file or moving to another computer, review and select it again. The profile stores the path and function names. Approval of the file contents stays local.

### Key spacing

Open **Devices & settings…**, select a **Display model** and click **Key spacing…**. GEX saves separate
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
to match the hardware. Use **Save to device** or publish again to replace
static images on an existing panel.

### Startup animation

With Companion running when GEX starts, **Made with GEX on startup** shows the complete
banner immediately when the temporary page opens. A brief highlight sweeps across the keys,
then GEX restores the previous page and removes the temporary page. GEX caches the rendered
images locally and redraws them when the artwork, key layout or spacing changes. Clear the
checkbox in **Devices & settings…** to disable the animation across profiles.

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
**Suggest two-way OSC**. Select **Mappings…** beside the press, left or right gesture.
The editor opens the matching OSC device input in the active edit mode or its nearest ancestor.
GEX creates the input automatically for a new address. All controls using the same input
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

## Update keys directly from a telemetry module { #user-module-api }

Inside any `TelemetryModule`, use the profile's shared controller. Page numbers start
at one. Rows and columns start at zero. Set a value on the leftmost key of a multi-key display.
Use the page number shown by the designer. For script-owned readouts choose **Direct feedback** and leave **Feedback** and **Press / release** empty. A command with pressed or state artwork can otherwise drive automatic updates. For a combined input and indicator, use a [per-key callback](#bitfocus-callback-api).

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
