# Star Citizen hauling catalog

Run GEX from the source checkout. The catalog is loaded on demand as a Python profile plugin.

1. In GEX, enable the Overlay module and Web Services. On profile activation, the plugin adds a **Hauling Web Host** page if the profile has no Web page. GEX uses that page to start its Overlay/Web listener, which also serves the catalog.
2. Open the profile's **Plugins** tab and add `plugin.py` from this folder. Keep its companion files alongside it. Assign **Capture hauling contract** by pressing a joystick button and select the GEX **Capture mode** where the button should work.
3. Click **Open Hauling Catalog** in the plugin settings. With design-time Web Services enabled, this works while the profile is stopped. You can also choose **Star Citizen Hauling Catalog** from the Overlay/Web **Pages** index once the catalog is open or the profile is active.
4. To capture new contracts, activate the GEX profile. Open the in-game Contracts → Offers screen in Star Citizen, select a hauling offer, and keep the game in the foreground. Press the configured joystick button after the contract loads. The web page updates when the capture finishes.

The capture crops are based on the 5120×1440 concept screenshots and scale to the game client. If the catalog reports unreadable panes, try borderless mode and adjust **Contract UI scale**, **Horizontal crop offset**, or **Vertical crop offset** in the plugin settings. A capture contains the visible part of the offer, including the list, header, details, and objectives. If an objective falls below the scroll boundary, it will be absent from that capture.

Each press records one offer while the previous capture slot is idle. Screenshots and OCR results persist in `sc-hauling/catalog.sqlite3` under the GEX user data directory. The catalog is accessible to devices that can reach the Overlay/Web listener during runtime and while its design preview is open.

## Catalog and loading plan

Select one or more saved contracts. The page combines quantities by location, action, and commodity. It estimates boxes for each cargo lot before totaling them by size, so separate contracts keep their own packing assumptions. The size selector includes every supported size, including 32 SCU. An override above a recognized contract size changes the estimate and is flagged on the page.

A pickup with one source inherits its quantity from the corresponding delivery if the offer omits the pickup quantity. A pickup with multiple sources keeps each unstated amount unknown. The screenshot and raw OCR text for each selected contract are available under **Contract screenshots and recognized text**.

Under **Share to Discord**, copy the **Route**, **Cargo by location**, and **Contracts** sections separately. Longer sections have numbered parts. Paste each part as its own message. The colored markers identify pickups, drop-offs, and box sizes on Discord. Calculate a route to enable its copy buttons. **Download full .md** saves all three sections in one file.

**Preview PNG** and **Download plan PNG** generate one color-coded image with the route, cargo and selected contracts. If the complete PNG exceeds 20 MB, either button opens numbered images with individual copy and download controls. Use **Open full size** to read the original image. The PNGs show the generation date and time in the browser's time zone.

**Delete selected screenshots** keeps the contract records and OCR. **Delete selected records** also removes the associated screenshots. **Clear all** empties this hauling catalog. Each destructive action asks for confirmation in the browser. The existing Overlay/Web listener provides LAN access to this page, including these catalog controls, so use it on a trusted network.

## Route planner

Choose a **Home base** in the GEX plugin settings to set a default starting location. You can override it with **Current location** on the web page. The browser remembers the last valid starting location, and a change to the plugin's home base sets a new starting point. The route updates automatically when the selected contracts change. **Find shortest route** also lets you retry after editing a chart proxy. A system suffix distinguishes shared names such as **Stanton Gateway (Nyx)**. When an OCR place cannot be matched, select a nearby chart proxy for its distances. Missing objectives need a clearer capture before planning that contract.

The open travelling-salesman search minimizes modeled quantum distance and uses fewer gateway jumps to break ties. It respects each delivery's pickup dependencies, permits revisits, and ends at the final delivery. The result is marked approximate if the exact search reaches its state limit. Distances use fixed chart coordinates in meters and gateway links. They omit jump tunnel distance and time, travel obstructions, ship capacity, fuel, and planetary rotation.

The bundled `chart.json` combines the [Dumper’s Repo system charts and navigation data](https://github.com/Sinedrone-Sentinel/dumpers_repo/blob/main/docs/DATA_SOURCES.md) for Stanton, Pyro, and Nyx. The snapshot revision and build are in its source metadata. The Apache license and attribution are in `CHART-LICENSE.txt` and `CHART-NOTICE.txt`. The two microTech sites in the sample contracts use a static projection of [published body-local coordinates](https://github.com/Sammmy1036/Quantum/blob/main/locations.json). The page also links to the [RSI ARK Starmap](https://robertsspaceindustries.com/starmap) and [interactive in-game system charts](https://scblueprintfinder.duckdns.org/systems/).
