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
