# Button Designer User Guide

Use the **Button Designer** in **Overlay/Web** to build a push button, a latching switch, or a spring-return switch for an interactive panel. A physical input or game reading can drive the displayed position, and a touch or click can run a mapping through Loopback, write a profile state, or send a key.

## Open the designer

1. Open a profile and stop it while you edit. If **Overlay/Web** is missing, enable **Overlay** under **Options → Modules**.
2. Select the page you want to edit. In the widget palette, choose **Buttons → Custom Button**. To reopen a custom button, select it on the canvas and click **Edit Button…** in the inspector.
3. To start from a preset, choose one at the top of the dialog and click **Load example**. To reuse a control from a saved layout, click **Load from overlay…**, open a `.gexoverlay` package or a layout JSON such as **Overlay Demo.json**, and choose a button by page and name. Check the bindings before using a control from another profile.
4. Click **Add button** for a new control or **Apply** for an existing one. Position and resize it on the canvas, then save the profile.

Start with the standalone demo if you want to try a control with working bindings. Its custom buttons include a spring-return switch and guarded **Eject** keys with local audio feedback. [Load the Overlay Demo profile](use_cases_and_solutions.md#loopback-demo-profile)

## Set the positions and layout

On the **Button** tab, set its **Name**, the number of **Positions**, and the **Layout**. Use **Default position** to choose where a two- or three-position switch starts and where its spring-loaded positions return.

| Positions | How it works |
| --- | --- |
| **1 — Push button** | Configure **Released** and **Pressed** in the Positions tab. The default is Released. The Pressed row normally returns to Released when you lift your finger or mouse button. |
| **2 positions** | Choose between **First** and **Last**. Use it for a two-position rocker or toggle. |
| **3 positions** | Choose between **First**, **Center**, and **Last**. Set Center as the default if the outer positions should spring back to the middle. |

For a multi-position switch, **Vertical** places the positions from top to bottom. **Horizontal** places them from left to right. On the **Positions** tab, select a position and enable **Return to default when released** if it should be temporary. Leave the option clear for a latching position.

## Bind feedback and touch

Add or apply the design and select the widget on the canvas.

1. Open **Input Bindings…** and select the position’s feedback tab, such as **Pressed feedback**. Choose a physical or virtual button, a keyboard or mouse input, a profile state, OSC, game telemetry, or a custom module. Use **Use this binding** to turn the feedback off temporarily, or **Clear** to remove it.
2. Open **Output mappings…** and select the position’s output tab, such as **Pressed**. Add **Virtual Remap**, **Map to State**, **Map to Keyboard/Mouse Ex**, or another button-compatible action. Each position can have multiple containers. A green dot marks positions with mappings. [Add, remove, and copy output containers](obs_overlay.md#output-mappings)

Selecting a position sends its pressed value and releases the other position triggers. A spring-loaded position returns to the default position on release. Choose a hold-style action if the destination should follow those press and release events.

For a self-contained test, create a named button on the **Loopback** tab. In the position’s **Output mappings…** tab, add **Virtual Remap** and select the named Loopback button. You can select the same Loopback input on the position’s feedback tab to reflect its state on the panel. [Set up a Loopback mapping](devices/loopback_device_user_guide.md#write-to-a-loopback-input)

Enable **Interactive** on the page and activate the profile. Press and release the button on the live panel and check its Loopback input in **Input Viewer**. For a spring-return position, verify that it returns to the default on release.

## Add PNG or SVG artwork

Use **Shared artwork** for images reused across positions. Click **Browse…** beside the layer you want to set. To change a layer for one position, select it under **Positions** and browse to a different image. **Clear** on that position restores the shared layer.

| Layer | Where it appears |
| --- | --- |
| **Face** | Behind the button graphic. Use it for the base or the panel face. |
| **Button graphic** | On top of the face. Use it for the cap, lever, or icon. |
| **Bezel** | On top of the face and button graphic. Use it for a trim ring or frame. |
| **Closed cover** and **Open cover** | Over the rest of the control when its protective cover is in the corresponding state. |

All layers fill the same widget rectangle. Give your files matching canvas dimensions or SVG view boxes, and use transparency so lower layers show through. If you supply face, button, or bezel artwork, include the parts you want visible. The built-in button body is used when those layers are empty. In **Positions**, change the selected position to preview its artwork.

![Shared artwork tab showing an SVG face and a transparent PNG icon combined in the preview](assets/button-designer-artwork.png)

## Add and test a protective cover

1. On the **Button** tab, check **Enable protective cover**. Set **Start with cover open** if you want the initial state to be open.
2. Toggle **Preview cover open** to inspect both states. The preview checkbox only changes the preview. If you supply cover art, configure **Closed cover** and **Open cover** in **Shared artwork** or under the selected position.
3. To run a mapping when the guard opens, apply the design, select the widget, and open **Output mappings… → Guard opened**. Add a **Play Sound/TTS** action that executes on press. The guard sends one pulse when it opens. [Set up a sound or spoken cue](actions/play_sound_user_guide.md#create-your-first-sound-mapping)
4. Enable **Interactive** on the page and activate the profile. On the live panel, double-tap **2× Open** to lift the cover. Press the button separately, then tap **Close** once to lower the guard. The closed cover blocks the button’s position triggers.

![Button tab showing the Eject example with its protective cover enabled and starting closed](assets/button-designer-guard.png)

In the standalone demo, open either Star Citizen panel from **Demo Home**. Double-tap the **Eject** guard to hear the Edge TTS warning on the GEX PC. The demo routes the guard and button mapping through local Loopback inputs. [Try the bundled demo](use_cases_and_solutions.md#loopback-demo-profile)

## Save, share, and troubleshoot

Save the profile after you add or apply a design. To share a page with its PNG and SVG layers, use **Export Overlay/Web** to create a `.gexoverlay` package. On the receiving profile, review the bindings after import. If the design uses actions attached to Loopback inputs, share the GEX profile as well so its mappings are available. [Share an overlay package](obs_overlay.md#share-an-overlay-package)

| Symptom | What to check |
| --- | --- |
| The control changes in the preview but does nothing in a browser | Enable **Interactive**, activate the profile, and test the live page. Check the position’s tab in **Output mappings…**. |
| The switch holds its position when you release it | Enable **Return to default when released** on that position and check the **Default position** on **Button**. |
| The cover opens but no sound plays | Check the **Guard opened** tab in **Output mappings…** and confirm **Play Sound/TTS** executes on press. The bundled demo routes the pulse through a Loopback button, so check the sound action on that Loopback input. |
| An imported position shows a question mark | Reassign the missing image on **Shared artwork** or **Positions**. The GEX system log lists the path it tried to load. |
| A keyboard shortcut works locally but fails from the Web panel | Check the Web page’s **Canvas → Keyboard target** and whether the target application is open. [Test an interactive Web control](web_overlay_user_guide.md#add-and-test-a-touch-control) |
