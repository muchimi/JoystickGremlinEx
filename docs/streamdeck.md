# Stream Deck and button panels

## How Stream Deck works with GEX

**Bitfocus Companion 5.2 or later is the recommended route.** It lets you design pages for a Stream Deck, a Loupedeck Live or another Companion-supported panel in the same GEX editor. Choose the [direct GEX Stream Deck bridge](#direct-gex-stream-deck-bridge) if you want to manage the keys through the Elgato app and GEX alone.

### Bitfocus Companion (recommended)

![GEX Bitfocus manager publishes pages to Companion. Companion sends key and dial events to GEX and displays feedback on Stream Deck, Loupedeck Live and other supported panels.](assets/gremlinex-bitfocus.png)

[Open the full-size Companion diagram](assets/gremlinex-bitfocus.png) · [Install Companion and create the API key](devices/bitfocus_companion_setup_guide.md#install-companion-and-create-an-api-key) · [Try the callback example](devices/bitfocus_companion_setup_guide.md#change-a-key-image-from-a-backing-module)

1. **Design the page.** Stop the profile and open **Tools → Bitfocus manager…** in GEX. Choose a surface, create or load a page and select a key. Give it a label and artwork for each state.
2. **Map the input.** Use **Actions…** to assign an OSC address and edit its mapping. For example, map a GEAR press to the simulator’s landing gear command. On a dial, configure the push and each turn direction separately.
3. **Choose feedback.** Use **Telemetry…** to select the gear-down reading. This lets the key light when the simulator confirms deployment, even if a physical switch commanded the gear. Other keys can display altitude, fuel or a multi-key gauge.
4. **Publish and test.** Choose **Publish new page** or **Update Companion page**, save the profile and activate it. Keep Companion running. It sends gestures to the GEX OSC listener. GEX updates the published keys through Companion’s HTTP location API, and Companion draws them on the surfaces showing that page.

Use the [Companion editor walkthrough](devices/bitfocus_companion_setup_guide.md#design-companion-pages-from-gex) for navigation, feedback addresses and multi-key layouts. Each panel can show its own page.

### Direct GEX Stream Deck bridge

The Elgato app manages the USB connection. Its **JG Ex Button** and **JG Ex Dial** actions send key presses, releases and dial movements to GremlinEx over a local WebSocket connection. GEX looks up the physical control on the active virtual page, runs its mapping and sends updated key images and titles back through the plugin.

![GremlinEx m77 Stream Deck architecture showing the two-way Elgato plugin bridge and a three-step page design example with a Flight page, a 15-key grid and two GEAR key appearances](assets/gremlinex-stream-deck.png)

[Open the full-size direct bridge diagram](assets/gremlinex-stream-deck.png)

One Elgato profile page can display many GEX layouts. For example, the same physical key can lower the gear on **Flight** and turn on a landing light on **Lights**. Leave the Elgato app running while GEX changes the keys.

## Direct bridge setup { #setup }

The following steps use the GEX Stream Deck device bridge. Skip them if you selected Companion.

1. Install the plugin from `streamdeck_plugin/` (see that folder’s README), or use **Options → Stream Deck → Install Stream Deck plugin…**. CodePath must be `app.html`.
2. In GremlinEx **Options → Stream Deck**, enable **Stream Deck bridge** (default port `9020`).
3. Place **JG Ex Button** (and **JG Ex Dial** if needed) on **one** Elgato profile page covering the whole grid — that page is the hardware viewport.
4. Property Inspector should show **Connected to JG Ex**. Each connected deck gets its own GEX device tab.
5. On the GEX Stream Deck tab: **left = pages**, **center = grid**, **right = actions** for the selected key (Overlay-inspired layout).

![Stream Deck tab in Options showing the bridge checkbox, port, and plugin installer button.](assets/gex-options-streamdeck.png)

## Design a Flight page

The diagram uses a 15-key deck. Use the same steps with the grid shown for your device.

1. **Choose a page on the left.** Open the connected deck’s tab and create two GEX pages, **Flight** and **Lights**. Start on Flight.
2. **Select a key in the center.** Choose the upper-left key and give it the title **GEAR**. Set a dark background for **Released** and a green one for **Pressed**. Use **Preview** to compare them.
3. **Assign an action on the right.** Add a **Basic** container and map the key to the simulator’s gear command or its [keyboard shortcut](actions/keyboard_ex_user_guide.md).
4. **Connect the pages.** Select the lower-right key, title it **LIGHTS** and add **Map to Stream Deck → Change Page** targeting page **2** on this deck. On Lights, add a **BACK** key using **Return to Last**.
5. **Save and test.** Activate the profile. Press **LIGHTS** and check that the physical keys change to the Lights layout. Press **BACK** to restore Flight.

**Press / Release** lights the GEAR key while you hold it. To indicate confirmed gear position, choose **GEX State** and select a [named state](devices/state_device_user_guide.md) that your profile updates from the simulator’s gear-down reading.

## Virtual pages (unlimited)

GEX identifies each mapping as `deviceId : kind : gexPage : slot` (1-based GEX page, slot from grid coordinates).

- Add as many pages as you need in the left page list (not limited by Elgato’s ~10 pages).
- **Map to Stream Deck → Change / Next / Previous / Return to Last** sets the active bank and paints titles/images onto live keys.
- Hardware presses resolve against the **active GEX page** + physical slot.
- Elgato profile pages / folders are optional cosmetics — not the source of truth for GEX banks.

## Key appearance and editing { #surface-completeness-designer }

On a selected key:

- Grid **Preview: Released | Pressed** toggle shows that state's icon/title/style on the designer keys.
- **Released / Pressed** (or **State OFF / State ON**) columns — each has icon, up to 3 title lines, and its own Style (font/align/background). Blank pressed/ON title falls back to released/OFF.
- **Appearance** driver — **Press / Release** follows the physical key hold; **GEX State** picks a named state and uses the OFF/ON looks instead.
- **Clear cell** / right-click Delete; **Wipe page** clears the edit page.
- Drag keys onto each other to swap; right-click Copy / Paste.
- Mapped JG Ex keys show a **green ●** badge. Keys that are **not** JG Ex Buttons on the hardware (other Stream Deck plugins) stay visible with a **red ●**. They can still get an icon and background in the designer (for GEX / overlay); mappings stay disabled until a JG Ex Button occupies that slot. Live presses briefly highlight the cell.
- **Stream Deck +** shows a **Dials** row under the key grid.

Use the right pane to add the same [containers](containers.md) and [actions](actions.md) available for other inputs.

## Surface variables

- Aliased variables sync from GEX States; changing a variable can push back to its alias.
- Variable/state changes re-evaluate appearance and **coalesced-paint** the active page.

## Multi-step keys

Use GEX containers on the right (including **Chain** with **Add Step**) for multi-step behavior on a Stream Deck key. Per-key Steps mode settings remain in the profile model for older mappings but are no longer exposed in the designer toolbar.

## Multi-device

- **One GEX tab per physical Stream Deck**.
- Tabs appear when the plugin reports the deck connected and hide on disconnect; profile mappings are kept.
- Old profiles under a single **Stream Deck** GUID still show a **Stream Deck (legacy)** tab until migrated.

## Map to Stream Deck

1. **Device** — pick a connected Stream Deck.
2. **Function** — **Change Page**, **Next Page**, **Previous Page**, or **Return to Last**.
3. **Page** — for Change Page: 1-based bank number (unlimited).
4. Optional **Auto-return** (Change / Next / Previous) — after a delay, go back to the page that was active before the switch.
5. **Return to Last** — immediately restore the page shown before the current one (history updates on every page change).
6. Optional **Test** switches immediately.

## Designer tips

- Right-click a key → **Link to page** to mirror the same position on another GEX bank (look + mappings). Linked keys show a purple **↗P#** badge; edit the source page instead of copy/paste.
- **Return to Last** (Map to Stream Deck) restores the previously shown bank.

## Related

- [Bitfocus Companion page designer](devices/bitfocus_companion_setup_guide.md#design-companion-pages-from-gex)
- [Overlay Widget Showcase](overlay_widget_showcase.md#panels-graphs-text-and-media)
