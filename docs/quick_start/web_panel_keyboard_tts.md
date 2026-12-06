# Quick start: Send a keyboard command from a Web panel

Build a one-button panel that sends a key to Windows. Add a spoken confirmation to the same button if you want audible feedback from the GEX computer.

## Create the button and its Loopback input

1. Stop the profile. In **Options → Modules**, enable **Overlay** and **Loopback** if needed. In **Options → Overlay/Web**, check **Enable web services**.
2. On the **Loopback** tab, add a **Button** named **Panel Command**. This is the profile input that the panel will press. [Create and name Loopback inputs](../devices/loopback_device_user_guide.md#create-and-name-inputs)
3. In **Overlay/Web**, select the vertical **Web** tab in the page list and click **New Page**. Select empty canvas space and turn on **Interactive** in the canvas settings.
4. Add a **Button** from the widget palette and give it a visible label, such as **Send A**. Open **Output mappings…**, add **Virtual Remap**, choose **Loopback**, and select **Panel Command** as a held button output. [Create and open a Web page](../web_overlay_user_guide.md#create-and-open-a-web-page) · [Add a touch control](../web_overlay_user_guide.md#add-and-test-a-touch-control)

![The Keyboard Test Web page in Overlay/Web with Interactive enabled and Send A selected](../assets/quick-start-web-panel.png)

## Send a key when the button is tapped

1. On the **Loopback** tab, select **Panel Command** and add a **Basic** container with **Map to Keyboard/Mouse Ex**. Select **A** as the output key for this test. Choose **Pulse Single**, enable **Execute on press**, and clear **Execute on release**.
2. Save and activate the profile. Open the panel using **Open in browser** on the GEX PC or its **LAN URL** on a phone or tablet on the same network. If opening on another device fails, check the [copy the LAN URL and open the page on a mobile device](web_panel_lan.md#enable-the-server-and-copy-the-lan-url).
3. Focus a blank text editor on the GEX PC and tap **Send A** on the phone. The editor should receive one **a**. If the browser is also on the GEX PC, set the **Map to Keyboard/Mouse Ex** action’s process target to the test editor and restart the profile so the action can find the editor window.
4. Once the test works, select the game’s shortcut as the action output. Set the action’s process target or the profile’s **Keyboard and mouse target** as needed. [Profile keyboard target](../usage.md#profile-settings) · [Keyboard output modes](../actions/keyboard_ex_user_guide.md#choose-an-output-mode)

If the key does not arrive, watch **Panel Command** in Input Viewer while you tap. A Loopback press confirms the Web binding. Check profile activation, the output key, and Windows focus next. [Monitor Loopback](../devices/loopback_device_user_guide.md#monitor-loopback-in-the-input-viewer)

## Add an optional spoken confirmation

1. Stop the profile and add **Play Sound/TTS** as a second action in the **Panel Command** container.
2. Choose **AI (Edge-TTS)**, enter a short phrase such as “Command sent,” and select a voice. Click **Generate** and preview it. New Edge-TTS speech needs an internet connection. Choose **TTS (local)** and an installed Windows voice for local generation.
3. Enable **Execute on press**, clear **Execute on release**, then save and reactivate the profile. Tap the panel once. The test key should fire and the phrase should play through the selected audio device on the GEX computer.

![Play Sound/TTS showing the Edge-TTS text, voice, generation, and preview controls](../assets/play-sound-edge-tts.png)

[Generate speech with Edge-TTS](../actions/play_sound_user_guide.md#ai-edge-tts) · [Use local TTS](../actions/play_sound_user_guide.md#tts-local) · [Choose the playback device](../actions/play_sound_user_guide.md#choose-the-playback-device)
