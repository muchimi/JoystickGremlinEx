# GEX Train Cab

1. Run Maestro Bridge 0.1.8 or newer. In GEX, open **Tools → Maestro Devices**, add the **gex-rail** profile, and select **Active on host** and **Include in Gremlin**.
2. Import **GEX Train Cab.gexoverlay** in the Overlay Editor, then open the page in a browser with **Interactive** enabled. The controls automatically bind when exactly one included **gex-rail** cab is active.
3. Start the simulator and calibrate the cab axes. The panel uses the Open Rails button legend for the two programmable rows. Other simulators may assign different actions to the same button numbers.

The four main levers travel continuously and snap near the marked neutral, setup, and brake detents. The wipers and headlights have three positions each. Move the bail-off control to **Hold to engage** and release it to return it to rest. The three-digit display reproduces the simulator's individual LED segments and decimal points. The **Speaker** lamp follows the simulator's speaker-enable report. Both use **GEX Rail** telemetry.

Run `python "examples/train cab/build_panel.py"` from the repository root to rebuild the package after changing its layout.
