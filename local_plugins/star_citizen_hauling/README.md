# Star Citizen hauling catalog

This development plugin is kept in the source checkout. Run the root sync_plugins.cmd to copy it to your GEX profile under plugins/star_citizen_hauling.

1. In GEX, enable the Overlay module and Web Services. The plugin registers its catalog directly with the Overlay/Web listener on profile activation.
2. Open the profile's **Plugins** tab and add `star_citizen_hauling/plugin.py` from your profile plugins folder. Keep its companion files alongside it. In **Configure Triggers**, select **Capture hauling contract**, choose a device and input, and optionally select a profile mode. Keyboard, joystick, gamepad, and configured OSC and MIDI inputs are available.
3. Click **Open Star Citizen Hauling Catalog** in the plugin settings. With design-time Web Services enabled, this works while the profile is stopped. You can also choose **Star Citizen Hauling Catalog** from the Overlay/Web **Pages** index once the catalog is open or the profile is active.
4. To capture new contracts, activate the GEX profile. Open the in-game Contracts → Offers screen in Star Citizen, select a hauling offer, and keep the game in the foreground. Press the configured joystick button after the contract loads. The web page updates when the capture finishes.

The capture crops are based on the 5120×1440 concept screenshots and scale to the game client. If the catalog reports unreadable panes, try borderless mode and adjust **Contract UI scale**, **Horizontal crop offset**, or **Vertical crop offset** in the plugin settings. A capture contains the visible part of the offer, including the list, header, details, and objectives. If an objective falls below the scroll boundary, it will be absent from that capture.

Each press records one offer while the previous capture slot is idle. Screenshots and OCR results persist in `sc-hauling/catalog.sqlite3` under the GEX user data directory. The catalog is accessible to devices that can reach the Overlay/Web listener during runtime and while its design preview is open.

## Catalog and loading plan

Select one or more saved contracts. The cargo summary shows the total delivery SCU and estimated box counts by size. Each delivery is counted once. After route calculation, the cargo tables follow the route's numbered stops. A location visited twice gets a separate table for each visit.

Use the **Max box size** dropdown next to a cargo stop to override the default for a contract. Stops with multiple contracts show one dropdown per contract. Changes apply at every stop for that contract and are saved in your browser. Choose **Use default** to clear the override. The page flags estimates that exceed a recognized contract size.

When an offer omits pickup quantities, the planner divides the remaining delivery SCU as evenly as possible among those pickup locations, using whole SCU. Stated quantities are kept, and the estimated quantities are marked as inferred. The screenshot and raw OCR text for each selected contract are available under **Contract screenshots and recognized text**.

Under **Share to Discord**, copy the **Route**, **Cargo by location**, and **Contracts** sections separately. Longer sections have numbered parts. Paste each part as its own message. The colored markers identify pickups, drop-offs, and box sizes on Discord. Calculate a route to enable its copy buttons.

Expand **Preview PNG** to see the route, cargo summary, box counts by size, and selected contracts with any box size overrides. Plans over 20 MB are split into numbered images. Use **Copy image** when your browser supports copying PNGs. The preview shows the generation date and time in the browser's time zone.

Turn on **Automatically copy updated PNGs to the clipboard** to copy new plans while this page is open, even with the preview collapsed. Open the page over HTTPS or from localhost. If the page is in the background, return to the tab to copy the latest update. For split plans, the first image is copied automatically. Copy the remaining images from the preview.

### Post plans with the Discord bot

1. In the [Discord Developer Portal](https://discord.com/developers/applications), create an application with a bot. In **Installation**, enable **Guild Install** and use the `bot` and `applications.commands` scopes. Grant **View Channels**, **Send Messages**, and **Attach Files**. For threads, also grant **Send Messages in Threads**. Use the install link to add it to your server. Leave the **Interactions Endpoint URL** blank so the bot can receive slash commands through its gateway connection.
2. In Discord, turn on **User Settings → Advanced → Developer Mode**. Copy your server ID and your own user ID, then enter them under **Discord server ID** and **Discord user ID** in the GEX hauling plugin settings.
3. Install the optional bot dependency with `python -m pip install -r local_plugins/star_citizen_hauling/requirements-discord.txt`. If you used a separate Python environment, enter its `python.exe` path under **Discord bot Python executable**.
4. Click **Start Discord Bot** in the plugin settings. In the new console, enter the bot token from the Developer Portal’s **Bot** page. You can provide it through the local `HAULING_DISCORD_BOT_TOKEN` environment variable for unattended startup.
   Enable **Auto-start Discord bot** to start it when the profile activates. GEX reuses an open bot console across profile activations. The console starts minimized and opens if you need to enter the token or review an error.
5. In the Discord text channel or thread you want, run **`/hauling_here`** once. The bot remembers the destination when it restarts. Only the configured user can select it. To move uploads to another channel or replace an unavailable destination, run the command in the new channel.
6. Open **Open Hauling Catalog** from GEX on the same PC. It connects to the running bot automatically and displays its status under **Share to Discord**. With automatic posting off, calculate a route and click **Sync to Discord** to the right of **Pickup and drop-off by location** to post the current plan. Enable **Automatically post hauling PNGs with the Discord bot** to post the current plan and later changes while the page stays open. If the PNG exceeds the server’s upload limit, the bot posts one numbered image per message. Clear the checkbox to stop automatic posts or close the console to stop the bot.

**Delete selected screenshots** keeps the contract records and OCR. **Delete selected records** also removes the associated screenshots. **Clear all** empties this hauling catalog. Each destructive action asks for confirmation in the browser. The existing Overlay/Web listener provides LAN access to this page, including these catalog controls, so use it on a trusted network.

## Route planner

Choose a **Home base** in the GEX plugin settings to set a default starting location. You can override it with **Current location** on the web page. The browser remembers the last valid starting location, and a change to the plugin's home base sets a new starting point. The route updates automatically when the selected contracts change. A system suffix distinguishes shared names such as **Stanton Gateway (Nyx)**. For an unmapped place, the planner uses a chart location named in the OCR text as its default proxy. For example, **Chawla's Beach on Pyro IV** uses **Pyro IV (Pyro)** for its coordinates. You can edit the proxy and click **Find shortest route**. Missing objectives need a clearer capture before planning that contract.

**Map Plugin Inputs** opens the mapping dialog for **Contract saved** and **Route generated**. Add containers and actions such as a voice prompt there. To send an OSC pulse as well, enable OSC in GEX and fill in **Route generated OSC address** in the hauling plugin settings. Use an address such as `/hauling/route-ready` and map that address in the **OSC** device using argument 1. Each successful route calculation sends integer `1` and then `0` to the local OSC device 125 ms later. Assign the voice prompt to the press. Leave the address blank to disable the trigger.

Use **Refresh Star Chart** in the hauling plugin settings to download the latest published data from Dumper’s Repo and Quantum. GEX validates the combined chart before updating `chart.json` beside the plugin. Open catalog pages refresh their location list and recalculate the selected route. If a source is unavailable or the data fails validation, the last working chart remains active.

Set **Default ship capacity (SCU)** in the GEX plugin settings, or enter **Ship capacity (SCU)** in the web planner. The browser remembers its override across sessions and uses it for new mission selections. A change to the plugin default resets the browser field to the new default. Leave the web field blank or set the plugin default to 0 for unlimited capacity.

The route search minimizes modeled quantum distance and uses fewer gateway jumps to break ties. With a ship capacity, it plans using estimated boxes, splits oversized shipments into multiple loads, and shows the ship's remaining cargo after each stop. Capacity planning requires the stated and inferred pickup quantities to add up to the delivery total. Routes end at the final delivery and are marked approximate if the exact search reaches its state limit. The distance model uses fixed chart coordinates and gateway links. It excludes jump tunnel time, travel obstructions, fuel, and planetary rotation.

The bundled `chart.json` combines the [Dumper’s Repo system charts and navigation data](https://github.com/Sinedrone-Sentinel/dumpers_repo/blob/main/docs/DATA_SOURCES.md) for Stanton, Pyro, and Nyx. The snapshot revision and build are in its source metadata. The Apache license and attribution are in `CHART-LICENSE.txt` and `CHART-NOTICE.txt`. The two microTech sites in the sample contracts use a static projection of [published body-local coordinates](https://github.com/Sammmy1036/Quantum/blob/main/locations.json). The page also links to the [RSI ARK Starmap](https://robertsspaceindustries.com/starmap) and [interactive in-game system charts](https://scblueprintfinder.duckdns.org/systems/).
