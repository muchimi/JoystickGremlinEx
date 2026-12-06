---
title: "Open a Flight Sim Button Panel on a Phone or Tablet"
description: "Use a phone or tablet as a touchscreen cockpit panel. Enable the GremlinEx Web server, copy the LAN URL, and open the panel in a mobile browser."
---

# Open a Flight Sim Button Panel on a Phone or Tablet { #quick-start-open-a-web-panel-on-a-phone-or-tablet }

Use your phone or tablet as a touchscreen button box for a flight simulator or Star Citizen. The Windows PC running GremlinEx serves the Web panel. Open its LAN URL in a browser on another device on the same local network.

## Create or load a Web page

1. Start GEX and open a profile. Enable **Overlay** under **Options → Modules** if the **Overlay/Web** tab is missing.
2. To try an existing panel, [find the examples folder](../web_overlay_user_guide.md#find-the-examples-folder) and [load the bundled Overlay Demo profile](../web_overlay_user_guide.md#loopback-demo-profile). To create a page, open **Overlay/Web**, select the vertical **Web** tab, and click **New Page**. Name it and add at least one widget so you can identify it in the browser.
3. To send input from the page, enable **Interactive** and assign the control a writable binding. A display-only page can stay non-interactive. Save the profile. [Connect a Web button to a keyboard action](web_panel_keyboard_tts.md)

![Overlay/Web editor showing the Web tab, the selected page, the LAN URL, the copy button, and Open in browser](../assets/quick-start-web-panel.png)

## Enable the server and copy the LAN URL

1. On the GEX PC, open **Options → Overlay/Web** or click **Configure…** next to the page’s **LAN URL**. Check **Enable web services** and apply the change.
2. Check **Web server port**. The default is TCP **9100** and all Web pages share it. Click **Firewall Setup…** to configure access on a Private Windows network if needed.
3. Back in **Overlay/Web**, select the page and click **Open in browser** to confirm it loads on the PC. Activate the profile to run mappings. To keep the pages served with the profile stopped, enable **Keep web server running in design mode**.
4. Next to **LAN URL**, choose the IP for the PC’s Ethernet or Wi-Fi connection that reaches the phone or tablet, then click the copy button. If several addresses are listed, avoid loopback addresses such as **127.0.0.1** and interfaces for unrelated VPNs or virtual networks.

![Dark-mode Web server settings showing Enable web services, Web server port, Host IP, LAN URL, and Firewall Setup](../assets/web-services-settings-dark.png)

## Open the page on the mobile device

Connect the phone or tablet to the same local network as the PC. Paste the copied address into the mobile browser’s **address bar**. You can send yourself the link or type it. Include **http://**, the displayed port, and the **?page=** part if you want that exact page. For example, **http://192.0.2.10:9100/** represents a server address without a specific page. Use the address shown in your own GEX editor.

If the browser opens the page chooser, use **Pages** to select a panel. Bookmark the page once it works. If the PC’s IP or port changes, copy the updated URL.

| Symptom | Check |
| --- | --- |
| The PC browser cannot open the panel | Check **Enable web services**, the server status, and the configured port. If a different application uses that port, use **Find available port** and copy the new URL. |
| It works on the PC only | Check the LAN address, the Private-network firewall rule, and whether guest Wi-Fi isolates devices. |
| The panel displays but buttons do nothing | Check **Interactive**, activate the profile, and verify the button’s binding and mapped action. |

Keep the server on a trusted LAN. GEX serves the panels over HTTP without a sign-in or PIN. [Firewall setup and manual rule](../web_overlay_user_guide.md#allow-http-through-windows-firewall) · [Web overlay troubleshooting](../web_overlay_user_guide.md#troubleshooting)
