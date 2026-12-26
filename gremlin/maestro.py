# Copyright (C) 2026 EMCS (Gremlin Ex (GEX) contributions)
#
# Written for Gremlin Ex by Muchimi
# Some portions are derived from the original 2019 Joystick Gremlin by Lionel Ott and other contributors.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""GEX HIDMaestro Bridge service and interface.


The GEX Maestro Bridge Service is a background Windows service that lets GEX communicate with HIDMaestro devices without
requiring direct administrator privileges.  The Bridge Service is a separate open source project on GitHub written in C#.

Details on the Maestro Bridge Service: https://github.com/muchimi/GEXMaestroBridgeService

Details on the HIDMaestro open source project: https://github.com/hifihedgehog/HIDMaestro

In order to use HIDMaestro devices with GEX, the bridge service must be installed and running on the machine that will use Maestro virtual devices.
This can be the same machine as GEX, or a different machine on the same network.

The bridge service talks to GEX over the OSC protocol using IPv4 UDP.  This allows relatively simple, readable and low
overhead two way binary communication between GEX (Python/C++) and the bridge service (HIDMaestro/C#).

The use of the OSC protocol is distinct from the OSC device support in GEX, so runs on a separate IP/Port/Channel.

This design eliminates the need for GEX to talk directly to .NET, and the OSC protocol offers easier cross-language communication.
The use of OSC is similar to the OSC commands used by other OSC devices to exchange data with GEX so will be familiar.
The translation layer that maps GEX mapping actions to VJOY is identical for Maestro devices.
In other words, from GEX's perspective, a Maestro device behaves just like a Vjoy device.

The GEX is able, via this module and the bridge service, to:
- Enumerate available HIDMaestro profiles, definitions, and devices.
- Create, activate, rename, and remove joystick and gamepad (xbox 360 wireless emulated) devices via Maestro.
- Output via vjoy remap to a Maestro gamepad device automatically maps the corresponding axes, buttons, and hats to the gamepad controller.
- Query and manage connected HIDMaestro devices.
- Obtain axis, button and hat states from connected HIDMaestro devices.
- Send axis, button and hat states to connected HIDMaestro devices asynchronously.
- Provides an interface to manage these services in the GEX user interface.

This is managed from within GEX's Maestro devices option dialog so that GEX is aware of Maestro devices it can use.
Mapping to Maestro devices is done via the usual vjoy remap and the bridge service handles all the necessary translations.
This is designed so a Maestro device looks exactly like a Vjoy device.

Identifier terminology used in this module:
- service_device_id: one device's unique ID within a bridge host/port, such as "gex-1".
  Device/definition JSON calls this "id". OSC delete and control commands use this ID.
- profile_id: a reusable device layout/template. Many service devices can share it.
  Profile JSON calls this "id"; device definitions refer to it as "profileId".
- display_name: the human-readable "name". It can change and need not be unique.
- DeviceSummary.device_id: Gremlin's normalized device GUID, separate from the service ID.
- controller index/virtual_id: Gremlin's output slot number, separate from either ID.
Capabilities JSON also has an "id" whose meaning depends on the device kind; see MaestroProfileInfo.

Firewall rules must allow the UDP traffice on the given port.

To test connectivity on a different machine, use ncat (nmap) with the appropriate IP and port.
- on the machine listening to a port (8010), run the command from a command line:
  `ncat -lu 8010`

- on the machine sending to the port (8010), run the command from a command line:
  `ncat -u <IP_OF_LISTENING_MACHINE> 8010`

- Flip the roles on the machine to test the reverse direction of communication (8011 default)
  - on the machine listening to a port (8011), run the command from a command line:
    `ncat -lu 8011`

  - on the machine sending to the port (8011), run the command from a command line:
    `ncat -u <IP_OF_LISTENING_MACHINE> 8011`


LIMITATIONS:
- The Maestro bridge currently only supports UDP communication.
- Firewall rules must allow UDP traffic on the specified ports.
- Max number of joystick devices for Maestro has no published limit and was tested with up to 16 by GEX.
  That number will far exceed in most cases the number of devices supported by a game although XPlane supports 256.
- Max number of gamepads is 4 because that is an XINPUT maximum spec (player 1 to 4).


HIDMaestro - Default Embedded Profile Catalog
Retrieved: November 3, 2026
Repository: https://github.com/hifihedgehog/HIDMaestro
Branch snapshot: master
Commit: 77c4ddbad6cff428e79bc5f76d84eeef85cc8c7f
Profile count: 337

Profile ID                                 | Display name                                                | Vendor                         | Device type
-------------------------------------------+-------------------------------------------------------------+--------------------------------+------------
8bitdo-pro-2                               | 8BitDo Pro 2                                                | 8BitDo                         | gamepad
8bitdo-retro-mechanical-keyboard           | 8BitDo Retro Mechanical Keyboard                            | 8BitDo                         | keyboard
8bitdo-sn30-pro                            | 8BitDo SN30 Pro                                             | 8BitDo                         | gamepad
8bitdo-ultimate-wired                      | 8BitDo Ultimate Wired Controller                            | 8BitDo                         | gamepad
p5general-activtor                         | P5 General (PS5-compatible Activtor)                        | Activtor                       | gamepad
circuitpython-gamepad                      | Adafruit CircuitPython Standard Gamepad                     | Adafruit                       | gamepad
amazon-luna-ble                            | Amazon Luna Controller (Bluetooth LE)                       | Amazon                         | gamepad
amazon-luna-usb                            | Amazon Luna Controller (USB)                                | Amazon                         | gamepad
apple-keyboard-a1243                       | Apple Keyboard A1243                                        | Apple                          | keyboard
apple-magic-keyboard-a1644                 | Apple Magic Keyboard A1644 (USB)                            | Apple                          | keyboard
apple-magic-keyboard-touch-id-numeric      | Apple Magic Keyboard with Touch ID and Numeric Keypad (USB) | Apple                          | keyboard
apple-pro-mouse                            | Apple Pro Mouse                                             | Apple                          | mouse
apple-wireless-keyboard                    | Apple Wireless Keyboard (Bluetooth)                         | Apple                          | keyboard
asetek-forte-pedals                        | Asetek SimSports Forte Pedals                               | Asetek                         | pedals
asetek-forte                               | Asetek SimSports Forte Wheelbase                            | Asetek                         | wheel
asetek-invicta-pedals                      | Asetek SimSports Invicta Pedals                             | Asetek                         | pedals
asetek-invicta                             | Asetek SimSports Invicta Wheelbase                          | Asetek                         | wheel
asetek-la-prima                            | Asetek SimSports La Prima Wheelbase                         | Asetek                         | wheel
asetek-tony-kanaan                         | Asetek SimSports Tony Kanaan Wheelbase                      | Asetek                         | wheel
asus-rog-gladius                           | ASUS ROG Gladius                                            | ASUS                           | mouse
asus-rog-spatha                            | ASUS ROG Spatha                                             | ASUS                           | mouse
cammus-c12                                 | Cammus C12 Wheelbase                                        | Cammus                         | wheel
cammus-c5                                  | Cammus C5 Wheelbase                                         | Cammus                         | wheel
ch-combatstick                             | CH Products Combatstick                                     | CH Products                    | joystick
ch-f16-combat-stick                        | CH Products F-16 Combat Stick                               | CH Products                    | joystick
ch-fighterstick                            | CH Products Fighterstick                                    | CH Products                    | joystick
ch-flight-sim-yoke                         | CH Products Flight Sim Yoke                                 | CH Products                    | other
ch-pro-pedals                              | CH Products Pro Pedals                                      | CH Products                    | pedals
ch-pro-throttle                            | CH Products Pro Throttle                                    | CH Products                    | other
ch-throttle-quadrant                       | CH Products Throttle Quadrant                               | CH Products                    | other
cherry-g83-rs6000                          | Cherry G83 (RS 6000)                                        | Cherry                         | keyboard
cherry-kc-6000-slim                        | Cherry KC 6000 Slim                                         | Cherry                         | keyboard
cherry-strait-3                            | Cherry Strait 3.0                                           | Cherry                         | keyboard
cooler-master-ck352                        | Cooler Master CK352                                         | Cooler Master                  | keyboard
corsair-harpoon-rgb-wireless               | Corsair Harpoon RGB Wireless                                | Corsair                        | mouse
corsair-k55-rgb-pro-xt                     | Corsair K55 RGB PRO XT                                      | Corsair                        | keyboard
corsair-k70-rgb-mk2-low-profile            | Corsair K70 RGB MK.2 Low Profile                            | Corsair                        | keyboard
corsair-k70-rgb-rapidfire                  | Corsair K70 RGB RAPIDFIRE                                   | Corsair                        | keyboard
corsair-k95-rgb-platinum-xt                | Corsair K95 RGB Platinum XT                                 | Corsair                        | keyboard
corsair-m65-rgb-ultra                      | Corsair M65 RGB Ultra                                       | Corsair                        | mouse
corsair-scimitar-rgb-elite                 | Corsair Scimitar RGB Elite                                  | Corsair                        | mouse
corsair-strafe-rgb                         | Corsair STRAFE RGB                                          | Corsair                        | keyboard
daemonbite-nes                             | DaemonBite NES Controller Adapter                           | DaemonBite                     | gamepad
daemonbite-genesis                         | DaemonBite Sega Genesis/Saturn Controller Adapter           | DaemonBite                     | gamepad
daemonbite-snes                            | DaemonBite SNES Controller Adapter                          | DaemonBite                     | gamepad
dell-ms116                                 | Dell MS116                                                  | Dell                           | mouse
dragonrise-dvtech-js19                     | DragonRise DVTech JS19 Gamepad                              | DragonRise                     | gamepad
dragonrise-0006                            | DragonRise Generic Gamepad (PC TWIN SHOCK)                  | DragonRise                     | gamepad
dragonrise-twin-shock-0006                 | DragonRise PC TWIN SHOCK Gamepad                            | DragonRise                     | gamepad
retrolink-snes-0011                        | Retrolink/DragonRise SNES USB Controller                    | DragonRise                     | gamepad
drevo-blademaster-te                       | DREVO BladeMaster TE                                        | DREVO                          | keyboard
ducky-dk2108                               | Ducky DK2108                                                | Ducky                          | keyboard
fanatec-clubsport-handbrake                | Fanatec ClubSport Handbrake V1.5                            | Fanatec                        | other
fanatec-clubsport-pedals-v3                | Fanatec ClubSport Pedals V3                                 | Fanatec                        | pedals
fanatec-clubsport-shifter                  | Fanatec ClubSport Shifter SQ V1.5                           | Fanatec                        | other
fanatec-clubsport-v2                       | Fanatec ClubSport V2 Wheelbase                              | Fanatec                        | wheel
fanatec-clubsport-v25                      | Fanatec ClubSport V2.5 Wheelbase                            | Fanatec                        | wheel
fanatec-csl-dd                             | Fanatec CSL DD Wheelbase                                    | Fanatec                        | wheel
fanatec-csl-elite-pedals-lc                | Fanatec CSL Elite Pedals LC V1                              | Fanatec                        | pedals
fanatec-csl-elite-ps4                      | Fanatec CSL Elite PS4 Wheelbase                             | Fanatec                        | wheel
fanatec-csl-elite-pedals-v2                | Fanatec CSL Elite V2 Pedals                                 | Fanatec                        | pedals
fanatec-csl-elite                          | Fanatec CSL Elite Wheelbase                                 | Fanatec                        | wheel
fanatec-csl-pedals                         | Fanatec CSL Pedals                                          | Fanatec                        | pedals
fanatec-csr-elite                          | Fanatec CSR Elite Wheelbase                                 | Fanatec                        | wheel
fanatec-podium-dd1                         | Fanatec Podium DD1                                          | Fanatec                        | wheel
fanatec-podium-dd2                         | Fanatec Podium DD2                                          | Fanatec                        | wheel
ffbeast-joystick                           | FFBeast Force Feedback Joystick                             | FFBeast                        | joystick
ffbeast-rudder                             | FFBeast Force Feedback Rudder                               | FFBeast                        | pedals
ffbeast-wheel                              | FFBeast Force Feedback Wheel                                | FFBeast                        | wheel
vader-4-pro                                | Flydigi Vader 4 Pro                                         | Flydigi                        | gamepad
generic-dinput-gamepad                     | Generic DirectInput USB Gamepad                             | Generic                        | gamepad
mpg-hid-gamepad                            | MPG/FeralAI HID Gamepad (Hori FC Clone)                     | Generic                        | gamepad
ps3-alt-gamepad                            | PS3-compatible Alt Gamepad (GP2040-CE)                      | Generic                        | gamepad
tinyusb-generic-gamepad                    | TinyUSB Generic Gamepad (RP2040/ESP32)                      | Generic                        | gamepad
tinyusb-gamepad-no-reportid                | TinyUSB Standard Gamepad (No Report ID)                     | Generic                        | gamepad
nicohood-arduino-gamepad                   | NicoHood Arduino HID Gamepad (Generic)                      | Generic/Arduino                | gamepad
genius-gila                                | Genius Gila                                                 | Genius                         | mouse
genius-imperator                           | Genius Imperator                                            | Genius                         | keyboard
glorious-gmmk-pro                          | Glorious GMMK Pro                                           | Glorious                       | keyboard
stadia-controller-bt                       | Google Stadia Controller (Bluetooth)                        | Google                         | gamepad
stadia-controller-usb                      | Google Stadia Controller (USB)                              | Google                         | gamepad
simucube-1                                 | Simucube 1                                                  | Granite Devices                | wheel
simucube-2-pro                             | Simucube 2 Pro                                              | Granite Devices                | wheel
simucube-2-sport                           | Simucube 2 Sport                                            | Granite Devices                | wheel
simucube-2-ultimate                        | Simucube 2 Ultimate                                         | Granite Devices                | wheel
heusinkveld-handbrake-v2                   | Heusinkveld Handbrake V2                                    | Heusinkveld                    | other
heusinkveld-sequential-shifter             | Heusinkveld Sequential Shifter                              | Heusinkveld                    | other
heusinkveld-sprint-pedals                  | Heusinkveld Sprint Pedals                                   | Heusinkveld                    | pedals
heusinkveld-ultimate-pedals                | Heusinkveld Ultimate Pedals                                 | Heusinkveld                    | pedals
honeycomb-alpha                            | Honeycomb Alpha Flight Controls (Yoke)                      | Honeycomb                      | other
honeycomb-bravo                            | Honeycomb Bravo Throttle Quadrant                           | Honeycomb                      | other
hori-fighting-stick-alpha                  | HORI Fighting Stick Alpha (PS5)                             | HORI                           | arcadestick
hori-pcengine-mini                         | HORI PC Engine Mini Pad                                     | HORI                           | gamepad
hori-pokken-controller                     | HORI POKKEN Controller (Switch)                             | HORI                           | gamepad
hori-racing-wheel-apex                     | HORI Racing Wheel Apex                                      | HORI                           | wheel
hori-rap-v-kai                             | HORI Real Arcade Pro V Kai (Xbox)                           | HORI                           | arcadestick
hori-horipad-switch                        | HORIPAD for Nintendo Switch                                 | HORI                           | gamepad
hori-horipad-steam                         | HORIPAD Steam Controller                                    | HORI                           | gamepad
hp-usb-keyboard                            | HP USB Keyboard                                             | HP                             | keyboard
hyperx-alloy-elite-rgb                     | HyperX Alloy Elite RGB                                      | HyperX                         | keyboard
hyperx-pulsefire-dart                      | HyperX Pulsefire Dart (cable)                               | HyperX                         | mouse
hyperx-pulsefire-dart-receiver             | HyperX Pulsefire Dart (receiver)                            | HyperX                         | mouse
ibuffalo-snes                              | iBuffalo Classic USB SNES Gamepad                           | iBuffalo                       | gamepad
joypad-generic-hid                         | Joypad-OS Generic HID Gamepad                               | Joypad                         | gamepad
joypad-steam-input                         | Joypad-OS Steam Input Gamepad                               | Joypad                         | gamepad
joypad-xac                                 | Joypad-OS XAC-compatible Gamepad                            | Joypad                         | gamepad
kensington-slimblade                       | Kensington Slimblade Trackball                              | Kensington                     | mouse
keychron-q6                                | Keychron Q6                                                 | Keychron                       | keyboard
lenovo-thinkpad-compact-bluetooth-keyboard | Lenovo ThinkPad Compact Bluetooth Keyboard with TrackPoint  | Lenovo                         | keyboard
lenovo-ultraslim-wireless-combo            | Lenovo Ultraslim Wireless Combo (keyboard)                  | Lenovo                         | keyboard
leo-bodnar-pedals                          | Leo Bodnar SLI-M Pedals                                     | Leo Bodnar                     | pedals
logitech-bolt-receiver-keyboard            | Logitech Bolt Receiver (keyboard)                           | Logitech                       | keyboard
logitech-bolt-receiver-mouse               | Logitech Bolt Receiver (mouse)                              | Logitech                       | mouse
logitech-driving-force                     | Logitech Driving Force                                      | Logitech                       | wheel
logitech-driving-force-gt                  | Logitech Driving Force GT                                   | Logitech                       | wheel
logitech-driving-force-pro                 | Logitech Driving Force Pro                                  | Logitech                       | wheel
logitech-extreme-3d-pro                    | Logitech Extreme 3D Pro                                     | Logitech                       | joystick
logitech-formula-vibration                 | Logitech Formula Vibration Feedback Wheel                   | Logitech                       | wheel
logitech-g-pro-ps                          | Logitech G PRO Racing Wheel (PlayStation)                   | Logitech                       | wheel
logitech-g-pro-xbox                        | Logitech G PRO Racing Wheel (Xbox)                          | Logitech                       | wheel
logitech-g25                               | Logitech G25 Racing Wheel                                   | Logitech                       | wheel
logitech-g27                               | Logitech G27 Racing Wheel                                   | Logitech                       | wheel
logitech-g29                               | Logitech G29 Driving Force Racing Wheel                     | Logitech                       | wheel
logitech-g29-ps4                           | Logitech G29 Driving Force Racing Wheel (PS4 mode)          | Logitech                       | wheel
logitech-g403-hero                         | Logitech G403 HERO                                          | Logitech                       | mouse
logitech-g5                                | Logitech G5                                                 | Logitech                       | mouse
logitech-g500s                             | Logitech G500s                                              | Logitech                       | mouse
logitech-g502-hero                         | Logitech G502 HERO                                          | Logitech                       | mouse
logitech-g502-x                            | Logitech G502 X                                             | Logitech                       | mouse
logitech-g710                              | Logitech G710                                               | Logitech                       | keyboard
logitech-g810                              | Logitech G810                                               | Logitech                       | keyboard
logitech-g815                              | Logitech G815                                               | Logitech                       | keyboard
logitech-g903-lightspeed                   | Logitech G903 LIGHTSPEED                                    | Logitech                       | mouse
logitech-g920                              | Logitech G920 Driving Force Racing Wheel                    | Logitech                       | wheel
logitech-g923-ps                           | Logitech G923 Racing Wheel (PlayStation)                    | Logitech                       | wheel
logitech-g923-xbox                         | Logitech G923 Racing Wheel (Xbox)                           | Logitech                       | wheel
logitech-f310                              | Logitech Gamepad F310                                       | Logitech                       | gamepad
logitech-gaming-mouse-g502                 | Logitech Gaming Mouse G502                                  | Logitech                       | mouse
logitech-gt-force                          | Logitech GT Force (WingMan FFG)                             | Logitech                       | wheel
logitech-m557                              | Logitech M557 (Bluetooth)                                   | Logitech                       | mouse
logitech-momo-racing                       | Logitech MOMO Racing (Black)                                | Logitech                       | wheel
logitech-momo-force                        | Logitech MOMO Racing Force (Red)                            | Logitech                       | wheel
logitech-mx-anywhere-3s                    | Logitech MX Anywhere 3S (Bluetooth)                         | Logitech                       | mouse
logitech-mx-master-3s                      | Logitech MX Master 3S (Bluetooth)                           | Logitech                       | mouse
logitech-mx510                             | Logitech MX510                                              | Logitech                       | mouse
logitech-mx518                             | Logitech MX518                                              | Logitech                       | mouse
logitech-rs-pedals                         | Logitech RS Pedals (Standalone)                             | Logitech                       | pedals
logitech-speed-force-wireless              | Logitech Speed Force Wireless (Wii)                         | Logitech                       | wheel
logitech-unifying-receiver-keyboard        | Logitech Unifying Receiver (keyboard)                       | Logitech                       | keyboard
logitech-unifying-receiver-mouse           | Logitech Unifying Receiver (mouse)                          | Logitech                       | mouse
logitech-usb-optical-mouse                 | Logitech USB Optical Mouse                                  | Logitech                       | mouse
logitech-usb-receiver-c52e-keyboard        | Logitech USB Receiver C52E (keyboard)                       | Logitech                       | keyboard
logitech-usb-trackball                     | Logitech USB Trackball                                      | Logitech                       | mouse
logitech-wingman-formula-gp                | Logitech WingMan Formula GP                                 | Logitech                       | wheel
logitech-f710                              | Logitech Wireless Gamepad F710                              | Logitech                       | gamepad
saitek-x52                                 | Saitek X52 Flight Control System                            | Logitech (Saitek)              | hotas
saitek-x52-pro                             | Saitek X52 Pro Flight Control System                        | Logitech (Saitek)              | hotas
microsoft-transceiver-v9-mouse             | Microsoft 2.4GHz Transceiver v9.0 (mouse)                   | Microsoft                      | mouse
microsoft-classic-intellimouse             | Microsoft Classic IntelliMouse                              | Microsoft                      | mouse
microsoft-designer-keyboard                | Microsoft Designer Keyboard (Bluetooth)                     | Microsoft                      | keyboard
microsoft-natural-ergonomic-4000           | Microsoft Natural Ergonomic Keyboard 4000                   | Microsoft                      | keyboard
microsoft-notebook-optical-mouse           | Microsoft Notebook Optical Mouse                            | Microsoft                      | mouse
microsoft-optical-mouse-tilt-wheel         | Microsoft Optical Mouse with Tilt Wheel                     | Microsoft                      | mouse
microsoft-sculpt-touch-mouse               | Microsoft Sculpt Touch Mouse (Bluetooth)                    | Microsoft                      | mouse
microsoft-wired-keyboard-600               | Microsoft Wired Keyboard 600                                | Microsoft                      | keyboard
sidewinder-force-feedback-2                | SideWinder Force Feedback 2 Joystick                        | Microsoft                      | joystick
xbox-360-arcade-stick                      | Xbox 360 Arcade Stick                                       | Microsoft                      | arcadestick
xbox-360-wired                             | Xbox 360 Controller (Wired)                                 | Microsoft                      | gamepad
xbox-360-type2                             | Xbox 360 Controller Type 2                                  | Microsoft                      | gamepad
xbox-360-dance-pad                         | Xbox 360 Dance Pad                                          | Microsoft                      | other
xbox-360-flight-stick                      | Xbox 360 Flight Stick                                       | Microsoft                      | flightstick
xbox-360-guitar-v1                         | Xbox 360 Guitar Controller v1                               | Microsoft                      | other
xbox-360-guitar-v2                         | Xbox 360 Guitar Controller v2                               | Microsoft                      | other
xbox-360-wheel-v1                          | Xbox 360 Racing Wheel v1                                    | Microsoft                      | wheel
xbox-360-wheel-v2                          | Xbox 360 Racing Wheel v2                                    | Microsoft                      | wheel
xbox-360-wireless                          | Xbox 360 Wireless Controller                                | Microsoft                      | gamepad
xbox-adaptive                              | Xbox Adaptive Controller                                    | Microsoft                      | gamepad
xbox-elite-v2-bt                           | Xbox Elite Series 2 Controller (Bluetooth)                  | Microsoft                      | gamepad
xbox-elite-v2-bt-v2                        | Xbox Elite Series 2 Controller (Bluetooth, PID 0x0B22)      | Microsoft                      | gamepad
xbox-elite-v1                              | Xbox Elite Wireless Controller Series 1                     | Microsoft                      | gamepad
xbox-elite-v2                              | Xbox Elite Wireless Controller Series 2                     | Microsoft                      | gamepad
xbox-one-original                          | Xbox One Controller (Original, Model 1537)                  | Microsoft                      | gamepad
xbox-one-rev1                              | Xbox One Controller (Rev 1, Model 1697)                     | Microsoft                      | gamepad
xbox-one-s-bt                              | Xbox One S Controller (Bluetooth)                           | Microsoft                      | gamepad
xbox-one-s-bt-full                         | Xbox One S Controller (Bluetooth): Full                     | Microsoft                      | gamepad
xbox-one-s                                 | Xbox One S Controller (Model 1708)                          | Microsoft                      | gamepad
xbox-series-xs-bt                          | Xbox Series X|S Controller (Bluetooth)                      | Microsoft                      | gamepad
xbox-series-xs                             | Xbox Series X|S Controller (Model 1914)                     | Microsoft                      | gamepad
mmos-ffb                                   | MMOS Force Feedback Wheel                                   | MMOS                           | wheel
moza-r12                                   | MOZA R12 Racing Wheelbase                                   | MOZA                           | wheel
moza-r16                                   | MOZA R16/R21 Racing Wheelbase                               | MOZA                           | wheel
moza-r3                                    | MOZA R3 Racing Wheelbase                                    | MOZA                           | wheel
moza-r5                                    | MOZA R5 Racing Wheelbase                                    | MOZA                           | wheel
moza-r9                                    | MOZA R9 Racing Wheelbase                                    | MOZA                           | wheel
nacon-bigben-ps4                           | BigBen Game Pad for PS3                                     | Nacon                          | gamepad
gamecube-adapter-hid                       | GameCube Controller Adapter (HID)                           | Nintendo                       | gamepad
gamecube-adapter                           | GameCube Controller Adapter (Wii U / Switch): Full          | Nintendo                       | gamepad
joypad-gc-adapter                          | Joypad-OS GameCube Adapter (HID)                            | Nintendo                       | gamepad
n64-nso                                    | N64 Controller (Nintendo Switch Online)                     | Nintendo                       | gamepad
switch2-joycon-l                           | Nintendo Switch 2 Joy-Con (L)                               | Nintendo                       | gamepad
switch2-joycon-r                           | Nintendo Switch 2 Joy-Con (R)                               | Nintendo                       | gamepad
switch2-pro-controller                     | Nintendo Switch 2 Pro Controller                            | Nintendo                       | gamepad
switch2-pro-controller-composite           | Nintendo Switch 2 Pro Controller: Full                      | Nintendo                       | gamepad
joycon-l                                   | Nintendo Switch Joy-Con (L)                                 | Nintendo                       | gamepad
joycon-r                                   | Nintendo Switch Joy-Con (R)                                 | Nintendo                       | gamepad
joycon-charging-grip                       | Nintendo Switch Joy-Con Charging Grip                       | Nintendo                       | gamepad
switch-pro                                 | Nintendo Switch Pro Controller                              | Nintendo                       | gamepad
switch-pro-usb                             | Nintendo Switch Pro Controller (USB)                        | Nintendo                       | gamepad
genesis-nso                                | Sega Genesis Controller (Nintendo Switch Online)            | Nintendo                       | gamepad
snes-nso                                   | SNES Controller (Nintendo Switch Online)                    | Nintendo                       | gamepad
obins-anne-pro-2                           | Obins Anne Pro 2                                            | Obins                          | keyboard
oddor-handbrake                            | Oddor USB Handbrake                                         | Oddor                          | other
openffboard                                | OpenFFBoard (Open-Source FFB Wheel)                         | OpenFFBoard                    | wheel
hhkb-classic                               | HHKB Classic                                                | PFU                            | keyboard
hhkb-professional                          | HHKB Professional (Topre)                                   | PFU                            | keyboard
hhkb-professional-jp                       | HHKB Professional JP                                        | PFU                            | keyboard
hhkb-studio                                | HHKB Studio (Bluetooth)                                     | PFU                            | keyboard
phoenixrc-pxrc                             | PhoenixRC 8-Axis Flight Controller                          | PhoenixRC                      | flightstick
pulsar-xlite-wireless                      | Pulsar Xlite Wireless                                       | Pulsar                         | mouse
pxn-v10                                    | PXN V10 Racing Wheel                                        | PXN                            | wheel
pxn-v12-lite                               | PXN V12 Lite Racing Wheel                                   | PXN                            | wheel
pxn-v12                                    | PXN V12 Racing Wheel                                        | PXN                            | wheel
pxn-vd6                                    | PXN VD6 WAS Bundle Racing Wheel                             | PXN                            | wheel
litestar-gt987                             | Lite Star GT987 Racing Wheel                                | PXN/Lite Star                  | wheel
rapoo-m50-plus-silent                      | Rapoo M50 Plus Silent                                       | Rapoo                          | mouse
raspberry-pi-400-keyboard                  | Raspberry Pi 400 Keyboard                                   | Raspberry Pi                   | keyboard
razer-basilisk-v2                          | Razer Basilisk V2                                           | Razer                          | mouse
razer-basilisk-v3-pro                      | Razer Basilisk V3 Pro                                       | Razer                          | mouse
razer-basilisk-v3-x-hyperspeed             | Razer Basilisk V3 X HyperSpeed                              | Razer                          | mouse
razer-blackwidow-v3-mini                   | Razer BlackWidow V3 Mini                                    | Razer                          | keyboard
razer-blackwidow-v4-pro                    | Razer BlackWidow V4 Pro                                     | Razer                          | keyboard
razer-blackwidow-v4-x                      | Razer BlackWidow V4 X                                       | Razer                          | keyboard
razer-cobra                                | Razer Cobra                                                 | Razer                          | mouse
razer-cynosa-chroma-pro                    | Razer Cynosa Chroma Pro                                     | Razer                          | keyboard
razer-deathadder-v2                        | Razer DeathAdder V2                                         | Razer                          | mouse
razer-deathadder-v3                        | Razer DeathAdder V3                                         | Razer                          | mouse
razer-deathadder-v3-pro                    | Razer DeathAdder V3 Pro                                     | Razer                          | mouse
razer-deathstalker-v2-pro                  | Razer DeathStalker V2 Pro                                   | Razer                          | keyboard
razer-huntsman-v3-pro                      | Razer Huntsman V3 Pro                                       | Razer                          | keyboard
razer-naga-trinity                         | Razer Naga Trinity                                          | Razer                          | mouse
razer-ornata-v3                            | Razer Ornata V3                                             | Razer                          | keyboard
razer-orochi-v2                            | Razer Orochi V2                                             | Razer                          | mouse
razer-panthera-ps4                         | Razer Panthera (PS4 Mode)                                   | Razer                          | arcadestick
razer-pro-type-ultra                       | Razer Pro Type Ultra                                        | Razer                          | keyboard
razer-viper-mini                           | Razer Viper Mini                                            | Razer                          | mouse
razer-viper-ultimate                       | Razer Viper Ultimate                                        | Razer                          | mouse
razer-viper-v3-pro                         | Razer Viper V3 Pro                                          | Razer                          | mouse
razer-wolverine-v3-pro                     | Razer Wolverine V3 Pro (Wired)                              | Razer                          | gamepad
redragon-m690-pro                          | Redragon M690 PRO                                           | Redragon                       | mouse
royuan-gamakay-lk67                        | GamaKay LK67                                                | Royuan                         | keyboard
sega-astro-city-mini                       | Sega Astro City Mini Controller                             | Sega                           | gamepad
sega-mega-drive-mini                       | Sega Mega Drive Mini Gamepad                                | Sega                           | gamepad
shanwan-gioteck-ps3                        | ShanWan/Gioteck PS3 Wireless Controller                     | ShanWan                        | gamepad
simagic-alpha                              | Simagic Alpha Wheelbase                                     | Simagic                        | wheel
simagic-gt-neo                             | Simagic GT Neo / EVO                                        | Simagic                        | wheel
snk-neogeo-mini                            | SNK Neo Geo Mini Controller                                 | SNK                            | gamepad
dualsense                                  | DualSense (PS5)                                             | Sony                           | gamepad
dualsense-composite                        | DualSense (PS5): Full                                       | Sony                           | gamepad
dualsense-bt                               | DualSense (PS5, Bluetooth, Launch Firmware)                 | Sony                           | gamepad
dualsense-edge                             | DualSense Edge (PS5)                                        | Sony                           | gamepad
dualsense-edge-composite                   | DualSense Edge (PS5): Full                                  | Sony                           | gamepad
dualsense-edge-bt                          | DualSense Edge (PS5, Bluetooth)                             | Sony                           | gamepad
dualshock-3                                | DualShock 3 (SIXAXIS)                                       | Sony                           | gamepad
dualshock-3-full                           | DualShock 3 (SIXAXIS): Full                                 | Sony                           | gamepad
dualshock-4-v1-full                        | DualShock 4 v1 (Console Pairing)                            | Sony                           | gamepad
dualshock-4-v1                             | DualShock 4 v1 (CUH-ZCT1)                                   | Sony                           | gamepad
dualshock-4-v2-bt                          | DualShock 4 v2 (Bluetooth)                                  | Sony                           | gamepad
dualshock-4-v2                             | DualShock 4 v2 (CUH-ZCT2)                                   | Sony                           | gamepad
dualshock-4-v2-composite                   | DualShock 4 v2 (CUH-ZCT2): Full                             | Sony                           | gamepad
ps3-remote                                 | PlayStation 3 Blu-ray Remote                                | Sony                           | other
ps-classic                                 | PlayStation Classic Controller                              | Sony                           | gamepad
ps-move                                    | PlayStation Move Motion Controller                          | Sony                           | other
dualsense-bt-full                          | DualSense (PS5, Bluetooth, Current Firmware)                | Sony Interactive Entertainment | gamepad
steelseries-kana                           | SteelSeries Kana                                            | SteelSeries                    | mouse
steelseries-rival                          | SteelSeries Rival                                           | SteelSeries                    | mouse
steelseries-rival-600                      | SteelSeries Rival 600                                       | SteelSeries                    | mouse
steelseries-srws1                          | SteelSeries SRW-S1 Steering Wheel                           | SteelSeries                    | wheel
taito-egret-ii-mini                        | Taito Egret II Mini Controller                              | Taito                          | gamepad
thrustmaster-t-flight-hotas-x              | Thrustmaster T-Flight HOTAS X                               | Thrustmaster                   | hotas
thrustmaster-t-gt                          | Thrustmaster T-GT Racing Wheel                              | Thrustmaster                   | wheel
thrustmaster-t-lcm-pedals                  | Thrustmaster T-LCM Pedals                                   | Thrustmaster                   | pedals
thrustmaster-t-rudder-pedals               | Thrustmaster T-Rudder Pedals                                | Thrustmaster                   | pedals
thrustmaster-t16000m                       | Thrustmaster T.16000M Joystick                              | Thrustmaster                   | joystick
thrustmaster-t-flight-hotas-4              | Thrustmaster T.Flight HOTAS 4                               | Thrustmaster                   | hotas
thrustmaster-t-flight-hotas-one            | Thrustmaster T.Flight HOTAS One                             | Thrustmaster                   | hotas
thrustmaster-t-flight-rudder-pedals        | Thrustmaster T.Flight Rudder Pedals                         | Thrustmaster                   | pedals
thrustmaster-t150                          | Thrustmaster T150 Racing Wheel                              | Thrustmaster                   | wheel
thrustmaster-t248                          | Thrustmaster T248 Racing Wheel                              | Thrustmaster                   | wheel
thrustmaster-t300rs-ps3-adv                | Thrustmaster T300RS (PS3 Advanced/F1 Mode)                  | Thrustmaster                   | wheel
thrustmaster-t300rs-ps3                    | Thrustmaster T300RS (PS3 Normal Mode)                       | Thrustmaster                   | wheel
thrustmaster-t300rs                        | Thrustmaster T300RS Racing Wheel                            | Thrustmaster                   | wheel
thrustmaster-t500rs                        | Thrustmaster T500 RS Racing Wheel                           | Thrustmaster                   | wheel
thrustmaster-t80                           | Thrustmaster T80 Racing Wheel                               | Thrustmaster                   | wheel
thrustmaster-th8a-shifter                  | Thrustmaster TH8A Gear Shifter                              | Thrustmaster                   | other
thrustmaster-tpr-pedals                    | Thrustmaster TPR Rudder Pedals                              | Thrustmaster                   | pedals
thrustmaster-ts-pc-racer                   | Thrustmaster TS-PC Racer                                    | Thrustmaster                   | wheel
thrustmaster-ts-xw                         | Thrustmaster TS-XW Racer                                    | Thrustmaster                   | wheel
thrustmaster-tx-xbox                       | Thrustmaster TX Racing Wheel (Xbox)                         | Thrustmaster                   | wheel
realforce-108us                            | Topre Realforce 108 US                                      | Topre                          | keyboard
realforce-rgb                              | Topre Realforce RGB                                         | Topre                          | keyboard
truly-ergonomic-cleave                     | Truly Ergonomic CLEAVE                                      | Truly Ergonomic                | keyboard
velocityone-flightstick                    | Turtle Beach VelocityOne Flightstick                        | Turtle Beach                   | flightstick
velocityone-race                           | Turtle Beach VelocityOne Race (Steering Wheel)              | Turtle Beach                   | wheel
velocityone-throttle                       | Turtle Beach VelocityOne Throttle                           | Turtle Beach                   | other
steam-controller-2                         | Steam Controller (2026)                                     | Valve                          | gamepad
steam-controller-composite                 | Steam Controller (Composite)                                | Valve                          | gamepad
steam-controller                           | Steam Controller (Wired)                                    | Valve                          | gamepad
steam-deck                                 | Steam Deck Controller                                       | Valve                          | gamepad
steam-deck-composite                       | Steam Deck Controller (Composite)                           | Valve                          | gamepad
varmilo-ma109c                             | Varmilo MA109C                                              | Varmilo                        | keyboard
virpil-constellation-alpha-cm2             | Virpil VPC Constellation Alpha (CM2 base)                   | Virpil                         | joystick
virpil-constellation-alpha-cm3             | Virpil VPC Constellation Alpha (CM3 base)                   | Virpil                         | joystick
virpil-constellation-alpha-warbrd          | Virpil VPC Constellation Alpha (WarBRD-D base)              | Virpil                         | joystick
virpil-control-panel-1                     | Virpil VPC Control Panel #1                                 | Virpil                         | other
virpil-control-panel-2                     | Virpil VPC Control Panel #2                                 | Virpil                         | other
virpil-mongoost-50cm2-throttle             | Virpil VPC MongoosT-50CM2 Throttle                          | Virpil                         | other
virpil-mongoost-50cm3-throttle             | Virpil VPC MongoosT-50CM3 Throttle                          | Virpil                         | other
vkbsim-gladiator-k-l                       | VKBsim Gladiator K (L)                                      | VKBSim                         | joystick
vkbsim-gladiator-k-r                       | VKBsim Gladiator K (R)                                      | VKBSim                         | joystick
vkbsim-gladiator-mcp                       | VKBsim Gladiator Modern Combat Pro                          | VKBSim                         | joystick
vkbsim-gladiator-evo-l                     | VKBsim Gladiator NXT/EVO (L)                                | VKBSim                         | joystick
vkbsim-gladiator-evo-r                     | VKBsim Gladiator NXT/EVO (R)                                | VKBSim                         | joystick
vkbsim-gunfighter                          | VKBsim Gunfighter (R)                                       | VKBSim                         | joystick
vkbsim-gunfighter-sce-l                    | VKBsim Gunfighter Mk.III SCE (L)                            | VKBSim                         | joystick
vkbsim-gunfighter-sce-r                    | VKBsim Gunfighter Mk.III SCE (R)                            | VKBSim                         | joystick
vkbsim-sem-thq                             | VKBsim NXT SEM THQ Module                                   | VKBSim                         | other
vkbsim-stecs                               | VKBsim STECS Throttle                                       | VKBSim                         | other
vrc2                                       | VRC-2 Car/Flight Controller                                 | VRC                            | other
vrs-dfp-pedals                             | VRS DirectForce Pro Pedals                                  | VRS                            | pedals
vrs-dfp-wheel                              | VRS DirectForce Pro Wheelbase                               | VRS                            | wheel
winwing-orion2-joystick                    | Winwing Orion 2 Joystick Base                               | Winwing                        | joystick
winwing-orion2-f16ex                       | Winwing Orion Throttle Base II + F16EX Handle               | Winwing                        | other
winwing-orion2-f18                         | Winwing Orion Throttle Base II + F18 Handle                 | Winwing                        | other
winwing-skywalker-pedals                   | Winwing Skywalker Metal Rudder Pedals                       | Winwing                        | pedals
winwing-ursa-minor                         | Winwing Ursa Minor Fighter Stick (R)                        | Winwing                        | joystick
xiaomi-mi-wireless-mouse                   | Xiaomi Mi Wireless Mouse                                    | Xiaomi                         | mouse
zowie-gaming-mouse                         | ZOWIE Gaming Mouse                                          | ZOWIE                          | mouse









"""

import json
import logging
import math
import queue
import re
import secrets
import socket
import struct
import threading
import time
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace

import psutil
from psygnal import Signal
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import QSignalBlocker, Slot
from shiboken6 import Shiboken

import dinput
import gremlin.config
import gremlin.joystick_handling
from dinput import GEX_MAX_DEVICES, GEX_PID_BASE, DeviceSummary
from gremlin.axis_bump import output_lock
from gremlin.input_types import InputType
from gremlin.rail_cab import AXIS_LABELS as RAIL_AXIS_LABELS
from gremlin.rail_cab import AXIS_SELECTORS as RAIL_AXIS_SELECTORS
from gremlin.rail_cab import BUTTON_LABELS as RAIL_BUTTON_LABELS
from gremlin.rail_cab import PRODUCT_ID as RAIL_PRODUCT_ID
from gremlin.rail_cab import PROFILE_ID as RAIL_PROFILE_ID
from gremlin.rail_cab import VENDOR_ID as RAIL_VENDOR_ID
from gremlin.singleton_decorator import SingletonDecorator
from gremlin.ui.ui_common import (
    Buttons,
    Icons,
    MessageBox,
    MessageBoxWarning,
    MessageBoxYesNo,
    QDataCheckbox,
    QDataComboBox,
    QDataIPLineEdit,
    QDataLabel,
    QDataLineEdit,
    QDataPushButton,
    QGroupBoxV,
    QIntLineEdit,
    QOnOffStatusfWidget,
    QRememberDialog,
    QScrollableWidget,
    QWarningWidget,
    getHContainer,
)
from gremlin.util import getHostIpSingle
from gremlin.worker import WorkManager

syslog = logging.getLogger("system")
AXIS_NAMES = ("X", "Y", "Z", "Rx", "Ry", "Rz", "Slider", "Dial")
HAT_POSITIONS = {
    (0, 0): 0,
    (0, 1): 1,
    (1, 1): 2,
    (1, 0): 3,
    (1, -1): 4,
    (0, -1): 5,
    (-1, -1): 6,
    (-1, 0): 7,
    (-1, 1): 8,
}
_LIST_REPLIES = {
    "/maestro_profiles": "/maestro_profile",
    "/maestro_definitions": "/maestro_definition",
    "/maestro_devices": "/maestro_device",
    "/maestro_system_devices": "/maestro_system_device",
}
_SINGLE_REPLIES = {
    "/maestro_ping": "/maestro_pong",
    "/maestro_create": "/maestro_created",
    "/maestro_create_custom": "/maestro_created",
    "/maestro_create_gamepad": "/maestro_created",
    "/maestro_activate": "/maestro_created",
    "/maestro_recreate": "/maestro_created",
    "/maestro_rename": "/maestro_renamed",
    "/maestro_remove": "/maestro_ok",
    "/maestro_delete": "/maestro_ok",
    "/maestro_delete_all": "/maestro_ok",
    "/maestro_capabilities": "/maestro_capabilities_result",
    "/maestro_state": "/maestro_state_result",
    "/maestro_reset": "/maestro_ok",
}

GEX_VENDOR_ID = 0x0001  # fake vendor ID
GEX_PRODUCT_ID = 0x0001  # legacy/default ID for noncanonical service IDs
GEX_JOYSTICK_PID_BASE = 0x4700  # project-local GEX joystick family; slot number is 1..256 (256 carries into 0x4800)
GEX_GAMEPAD_PID_BASE = 0x4800  # project-local GEX gamepad family; low byte is 1..4
MAX_GAMEPADS = 4  # this a hard limit imposed by XINPUT for players 1 to 4


def _osc_string(value):
    if "\0" in value:
        raise ValueError("OSC strings cannot contain NUL")
    data = value.encode("utf-8") + b"\0"
    return data + b"\0" * (-len(data) % 4)


def _encode_message(address, arguments):
    """Encode the scalar types used by Maestro protocol version 1."""
    tags, payload = ",", bytearray()
    for value in arguments:
        if isinstance(value, bool):
            tags += "T" if value else "F"
        elif isinstance(value, int):
            tags += "i"
            payload.extend(struct.pack(">i", value))
        elif isinstance(value, float):
            tags += "f"
            payload.extend(struct.pack(">f", value))
        elif isinstance(value, str):
            tags += "s"
            payload.extend(_osc_string(value))
        else:
            raise TypeError(f"Unsupported OSC argument: {type(value).__name__}")
    return _osc_string(address) + _osc_string(tags) + payload


def _decode_message(data):
    """Decode a service reply. The service sends individual OSC messages."""
    offset = 0

    def read_string():
        nonlocal offset
        end = data.index(b"\0", offset)
        value = data[offset:end].decode("utf-8")
        padded_end = (end + 4) & ~3
        if padded_end > len(data) or any(data[end:padded_end]):
            raise ValueError("Invalid OSC string padding")
        offset = padded_end
        return value

    address, tags = read_string(), read_string()
    if not address.startswith("/maestro_") or not tags.startswith(","):
        raise ValueError("Invalid Maestro OSC reply")
    values = []
    for tag in tags[1:]:
        if tag == "s":
            values.append(read_string())
        elif tag in "ifhd":
            fmt = ">" + {"h": "q"}.get(tag, tag)
            values.append(struct.unpack_from(fmt, data, offset)[0])
            offset += struct.calcsize(fmt)
        elif tag in "TF":
            values.append(tag == "T")
        else:
            raise ValueError(f"Unsupported OSC reply type: {tag}")
    if offset != len(data):
        raise ValueError("Trailing OSC reply data")
    return address, values


# A dialog worker can issue several requests, including recovery and refresh.
# Keep its diagnostics separate from concurrent startup and control traffic.
_management_reports = threading.local()
_device_operations = {
    "/maestro_create": "Create", "/maestro_create_custom": "Create joystick", "/maestro_create_gamepad": "Create gamepad",
    "/maestro_activate": "Activate", "/maestro_remove": "Deactivate", "/maestro_delete": "Delete",
    "/maestro_delete_all": "Delete all", "/maestro_recreate": "Recreate", "/maestro_rename": "Rename",
}


def _show_device_report(report, parent=None):
    long_report = len(report) > 1200 or report.count("\n") > 14
    MessageBoxWarning(
        title="Maestro device change",
        prompt="Open Show Details for the full Maestro error and blocking process list." if long_report else report,
        informative_text="Close any listed applications on the bridge host, then refresh the device list before retrying.",
        parent=parent or QtWidgets.QApplication.activeWindow(),
        width=550,
        copy_text=report,
    )


class MaestroServiceError(RuntimeError):
    """An error returned by MaestroOscService."""

    def __init__(self, address, code, description):
        super().__init__(f"{address}: {code}: {description}")
        self.address, self.code, self.description = address, code, description


class MaestroResult:
    """Outcome of a Maestro management request (success or error).

    ok          True for success, False for a service error
    address     command address the result belongs to (e.g. /maestro_delete)
    reply       raw reply address (e.g. /maestro_ok, /maestro_created, /maestro_error)
    args        extra reply arguments (for /maestro_ok: the echoed target arguments)
    data        JSON payload decoded to python objects when the reply carries one, else None
    code        error code from the service ("not_found", "bad_arguments", ...) or None
    message     error description or None
    error       the underlying exception (MaestroServiceError, TimeoutError, OSError) or None
    """

    __slots__ = ("address", "args", "code", "data", "error", "message", "ok", "reply")

    def __init__(self, ok, address, reply=None, args=(), data=None, code=None, message=None, error=None):
        self.ok, self.address, self.reply = ok, address, reply
        self.args, self.data = tuple(args), data
        self.code, self.message, self.error = code, message, error

    def __bool__(self):
        return self.ok

    def __repr__(self):
        if self.ok:
            return f"MaestroResult(ok, {self.address}, reply={self.reply}, args={self.args})"
        return f"MaestroResult(error, {self.address}, code={self.code}, message={self.message})"

    @classmethod
    def from_reply(cls, address, values):
        """Builds a success result from the reply values returned by MaestroOscClient.request()."""
        # values: [request id, ...]; /maestro_ok is [id, command address, target args...]
        rest = list(values[1:]) if isinstance(values, (list, tuple)) else []
        reply = _SINGLE_REPLIES.get(address)
        if reply == "/maestro_ok":
            return cls(True, address, reply, rest[1:])
        data = None
        # Pong service/version strings are OSC metadata, not JSON payloads.
        json_reply = reply in {
            "/maestro_created",
            "/maestro_renamed",
            "/maestro_capabilities_result",
            "/maestro_state_result",
        }
        if json_reply and rest and isinstance(rest[-1], str):
            try:
                data = json.loads(rest[-1])
            except ValueError:
                data = None
        verbose = gremlin.config.Configuration().verbose_mode_maestro
        if verbose:
            syslog.info(f"Maestro reply for {address}: [{'ok' if reply == '/maestro_ok' else reply}] {rest}")
        return cls(True, address, reply, rest, data)

    @classmethod
    def from_error(cls, address, error):
        """Builds an error result from an exception raised by MaestroOscClient.request()."""
        if isinstance(error, MaestroServiceError):
            return cls(
                False, error.address or address, "/maestro_error", (), None, error.code, error.description, error
            )
        code = "timeout" if isinstance(error, TimeoutError) else "transport_error"
        return cls(False, address, None, (), None, code, str(error), error)

    def raise_for_error(self):
        """Raises the underlying error if this result is a failure; returns self otherwise."""
        if not self.ok and self.error is not None:
            syslog.error(
                f"Maestro: reply: {self.reply} raised error for {self.address}: code={self.code}, message={self.message}"
            )
            raise self.error  # @IgnoreException
        return self


_RAIL_FEEDBACK = "/maestro_rail_feedback"


class MaestroOscClient:
    """Dedicated OSC transport, independent of GEX's user OSC input/output.

    A receiver drains control echoes/errors without blocking output callbacks.
    Management calls correlate by ID and retry identical packets from the same
    source socket, using the service's replay cache. Lists collect indexed rows
    even when completion arrives before the data or a retry repeats rows.
    """

    def __init__(self, host="127.0.0.1", port=8010, reply_host="127.0.0.1", reply_port=8011, timeout=3.0, attempts=3):
        self.destination = (socket.gethostbyname(host), port)
        self.timeout, self.attempts = timeout, attempts
        self._closed = threading.Event()
        self._send_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending = {}
        self._rail_device_id = None
        self._rail_source = None
        self.service_callback = None  # called with True on /maestro_start and False on /maestro_stop
        self._port = port
        self._host = host
        self._request_id = secrets.randbelow(1 << 30)
        self._tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # Two applications cannot correlate replies reliably on a shared
            # fixed destination port. Never enable SO_REUSEADDR here.
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self._rx.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self._rx.bind((reply_host, reply_port)) # @IgnoreException
            self._reply_endpoint = self._rx.getsockname()
            self._rx.settimeout(0.2)
        except OSError:
            # socket already used is the likely issue
            self._tx.close()
            self._rx.close()
            raise
        self._receiver = threading.Thread(target=self._receive, name="Maestro OSC replies", daemon=True)
        self._receiver.start()

    @classmethod
    def probe_version(cls, host, port, reply_host, reply_port) -> str | None:
        """Read the Bridge version through a temporary OSC connection."""
        try:
            with closing(cls(host, port, reply_host, reply_port)) as client:
                reply = client._request("/maestro_ping", timeout=0.5, attempts=1)
        except (OSError, MaestroServiceError, TypeError, ValueError, OverflowError):
            return None
        if len(reply) >= 4 and tuple(reply[1:3]) == ("MaestroOscService", 1) and isinstance(reply[3], str):
            return reply[3].strip() or None
        return None

    @property
    def host(self):
        """connected UDP host IP (IPV4 string)"""
        return self._host

    @property
    def port(self):
        """connected UDP port #"""
        return self._port

    def _send(self, packet):
        with self._send_lock:
            if self._closed.is_set():
                raise OSError("Maestro OSC client is closed")
            self._tx.sendto(packet, self.destination)

    def write(self, address, value):
        """Send a value-first control message without a management request ID."""
        packet = _encode_message(address, [value])
        reply = self._controller_pipe(packet)
        if reply is None:
            self._send(packet)
        elif reply:
            _, values = _decode_message(reply)
            syslog.error("MAESTRO HID: controller write failed for %s: %s", address, values)

    def _controller_pipe(self, packet):
        import os

        if os.environ.get("GEX_DEBUG_MAESTRO_PIPE") != "1" or not self.destination[0].startswith("127."):
            return None
        from gremlin.sendinput import send_maestro_controller_packet

        return send_maestro_controller_packet(packet)

    def request(self, address, *arguments, timeout=None, attempts=None) -> MaestroResult:
        """Send a management request and return the data in MaestroResult"""
        try:
            values = self._request(address, *arguments, timeout=timeout, attempts=attempts)  # @IgnoreException
        except (MaestroServiceError, TimeoutError, OSError) as error:
            if __debug__:
                syslog.error(f"MAESTRO: command error: [{address}] {error}")
            return MaestroResult.from_error(address, error)
        if address in _LIST_REPLIES:
            rows, total = values
            return MaestroResult(True, address, _LIST_REPLIES[address], (total,), rows)
        return MaestroResult.from_reply(address, values)

    def _request(self, address, *arguments, timeout=None, attempts=None):
        if address not in _LIST_REPLIES and address not in _SINGLE_REPLIES:
            raise ValueError(f"Not a Maestro management address: {address}")
        if timeout is None:
            timeout = self.timeout
            if _SINGLE_REPLIES.get(address) == "/maestro_created":
                # Windows HID provisioning can outlast ordinary query retries.
                # Wait for its result before a preset advances to the next ID.
                timeout = max(timeout, 30.0)
        replies = queue.Queue()
        with self._pending_lock:
            self._request_id = (self._request_id + 1) & 0x7FFFFFFF
            request_id = self._request_id
            self._pending[request_id] = replies
        blockers = {}
        failure = None
        try:
            packet = _encode_message(address, [request_id, *arguments])
            rows, done = {}, None
            for _ in range(self.attempts if attempts is None else attempts):
                self._send(packet)
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    try:
                        item = replies.get(timeout=max(0.001, deadline - time.monotonic()))  # @IgnoreException
                    except queue.Empty:
                        break
                    if item is None:
                        raise OSError("Maestro OSC client is closed")
                    reply, values = item
                    if reply == "/maestro_veto":
                        if len(values) == 3 and values[1] == address and isinstance(values[2], str):
                            blockers.update(dict.fromkeys(values[2].splitlines()))
                        continue
                    if reply == "/maestro_error":
                        raise MaestroServiceError(values[1], values[2], values[3])  # @IgnoreException
                    if address not in _LIST_REPLIES:
                        if reply == _SINGLE_REPLIES[address]:
                            # /maestro_ok is [id, command address, optional target args...]
                            if reply == "/maestro_ok" and (len(values) < 2 or values[1] != address):
                                continue
                            return values
                        continue
                    if reply == "/maestro_done" and len(values) == 5 and values[1] == address:
                        done = values
                    elif reply == _LIST_REPLIES[address] and len(values) == 3:
                        rows[values[1]] = values[2]
                    if done is not None:
                        expected = range(done[3], done[3] + done[4])
                        if all(index in rows for index in expected):
                            return [json.loads(rows[index]) for index in expected], done[2]
            detail = f"sent to {self.destination}, listening for replies on {self._reply_endpoint}"
            if not self._receiver.is_alive():
                detail += ", reply listener stopped"
            if address == "/maestro_ping" and self.destination[0].startswith("127."):
                try:
                    pid = psutil.win_service_get("GEXMaestroBridgeService").pid()
                    if pid:
                        sockets = psutil.Process(pid).net_connections(kind="udp4")
                        endpoints = sorted(f"{s.laddr.ip}:{s.laddr.port}" for s in sockets if s.laddr)
                        detail += f", bridge PID {pid} UDP endpoints: {', '.join(endpoints) or 'none'}"
                except (psutil.Error, OSError, AttributeError):
                    pass  # Service inspection is optional, including for a console bridge.
            raise TimeoutError(f"No complete Maestro reply for {address}: {detail}")  # @IgnoreException
        except (MaestroServiceError, TimeoutError, OSError) as exc:
            failure = str(exc)
            raise
        finally:
            with self._pending_lock:
                self._pending.pop(request_id, None)
            reports = getattr(_management_reports, "items", None)
            if blockers or (reports is not None and failure and address in _device_operations):
                target = arguments[0] if arguments and isinstance(arguments[0], str) else "selected devices"
                report = f"{_device_operations.get(address, address)} • {target} • {self.destination[0]}\n"
                report += (failure or "Windows blocked removal during this operation.") + "\n"
                if blockers:
                    report += "Blocking processes:\n" + "\n".join(blockers)
                    syslog.warning("MAESTRO: %s", report)
                else:
                    report += "The bridge reported no blocking process."
                if reports is not None:
                    reports.append(report)
                else:
                    gremlin.util.InvokeUiMethod(_show_device_report, report)

    def list(self, address):
        result, offset = [], 0
        while True:
            rows, total = self._request(address, offset, 100)  # @IgnoreException
            result.extend(rows)
            offset += len(rows)
            if offset >= total:
                return result
            if not rows:
                raise RuntimeError(f"Maestro list made no progress: {address}")

    @property
    def rail_device_id(self):
        return self._rail_device_id

    @rail_device_id.setter
    def rail_device_id(self, device_id):
        if device_id is not None and self._rail_source is None:
            from gremlin.telemetry.rail_cab import RailCabTelemetry

            self._rail_source = RailCabTelemetry()
        self._rail_device_id = device_id

    def _receive(self):
        rail_device = None
        next_rail_poll = 0.0
        while not self._closed.is_set():
            selected = self.rail_device_id
            if selected != rail_device:
                self._rail_source.clear()
                rail_device = selected
                next_rail_poll = 0.0
            now = time.monotonic()
            if rail_device is not None and now >= next_rail_poll:
                next_rail_poll = now + 0.25
                try:
                    packet = _encode_message(_RAIL_FEEDBACK, [rail_device])
                    pipe_reply = self._controller_pipe(packet)
                    if pipe_reply is None:
                        self._send(packet)
                    elif pipe_reply:
                        reply, values = _decode_message(pipe_reply)
                        if reply == _RAIL_FEEDBACK:
                            self._update_rail_feedback(rail_device, values)
                except OSError:
                    if self._closed.is_set():
                        return
            try:
                data, source = self._rx.recvfrom(65535)  # @IgnoreException
            except socket.timeout:  # noqa: UP041
                continue
            except OSError:
                if not self._closed.is_set():
                    syslog.exception("MAESTRO: reply listener failed")
                return
            if source[0] != self.destination[0]:
                continue
            try:
                reply, values = _decode_message(data)
                if reply == _RAIL_FEEDBACK:
                    self._update_rail_feedback(rail_device, values)
                    continue
                if reply in ("/maestro_start", "/maestro_stop"):
                    if self._rail_source is not None:
                        self._rail_source.clear()
                    callback = self.service_callback
                    if callback is not None:
                        callback(reply == "/maestro_start")
                    continue
                if reply == "/maestro_error" and len(values) != 4:
                    raise ValueError("Invalid Maestro error reply")
                with self._pending_lock:
                    pending = self._pending.get(values[0]) if values and type(values[0]) is int else None
                    if pending is not None and not reply.startswith(
                        (
                            "/maestro_axis/",
                            "/maestro_button/",
                            "/maestro_hat/",
                            "/maestro_gamepad_axis/",
                        )
                    ):
                        pending.put((reply, values))
                    elif reply == "/maestro_error":
                        syslog.error("MAESTRO: %s: %s: %s", *values[1:])
            except (ValueError, IndexError, struct.error) as error:
                syslog.warning("MAESTRO: invalid OSC reply: %s", error)

    def _update_rail_feedback(self, rail_device, values):
        if len(values) == 5 and rail_device is not None and values[0] == rail_device == self.rail_device_id:
            self._rail_source.update(*values[1:])

    def close(self):
        with self._send_lock:
            self._closed.set()
            self._tx.close()
            self._rx.close()
        with self._pending_lock:
            for pending in self._pending.values():
                pending.put(None)
        if threading.current_thread() is not self._receiver:
            self._receiver.join(timeout=1)
        if self._rail_source is not None:
            self._rail_source.clear()


@dataclass
class MaestroController:
    """One service device attached to a Gremlin output slot.

    ``service_device_id`` exposes the service's unique device ID; ``id`` is its
    original storage field. ``name`` is a potentially duplicated display name.
    ``index`` is the Gremlin output slot, not the service device ID.
    """

    index: int  # Gremlin output slot
    id: str  # Protocol device/definition "id"; prefer service_device_id when reading it
    name: str  # Display name only; not unique
    axis_count: int
    button_count: int
    hat_count: int
    profile: SimpleNamespace
    host: str  # host IP connected to
    port: int  # port number connected to
    axis_names: tuple = AXIS_NAMES
    kind: str = "custom"
    profile_type: str = ""
    identity_key: str | None = None
    instance_token: str | None = None
    hid_parent_id_prefix: str | None = None
    hid_path: str | None = None
    hid_index: int | None = None  # zero-based position in the HIDAPI scan
    windows_order: int | None = None  # one-based position among active GEX joysticks
    hid_order_valid: bool | None = None
    native_guids: tuple = ()  # HID/XUSB aliases verified against this instance
    profile_id: str = ""
    last_axis_outputs: dict = field(default_factory=dict, repr=False, compare=False)

    @property
    def service_device_id(self) -> str:
        """Unique device ID within this controller's bridge host/port."""
        return self.id

    @property
    def is_gamepad(self) -> bool:
        return self.kind == "gamepad" or self.profile_type.casefold() == "gamepad"

    @property
    def key(self) -> str:
        """Device identity across bridges: host + port + service_device_id."""
        return f"maestro://{self.host}:{self.port}/{self.service_device_id}"


_GEX_ID_PATTERN = re.compile(r"gex-(?:gp-)?(\d+)")


def is_valid_gex_id(device_id) -> bool:
    """GEX joystick/gamepad IDs are 1-based (gex-1.. / gex-gp-1..); other IDs are not GEX-managed and pass."""
    match = _GEX_ID_PATTERN.fullmatch(str(device_id))
    return match is None or 1 <= int(match.group(1)) <= (
        MAX_GAMEPADS if str(device_id).startswith("gex-gp-") else GEX_MAX_DEVICES
    )


def gex_product_id(device_id):
    """Stable hardware PID from the service ID, independent of display name/UI slot.

    The bridge also enforces this policy when restoring saved definitions.
    USB PIDs are vendor-scoped; these prefixes are a GEX convention.
    """
    match = re.fullmatch(r"gex-(gp-)?([1-9][0-9]*)", str(device_id))
    if match:
        number = int(match[2])
        if number <= (MAX_GAMEPADS if match[1] else GEX_MAX_DEVICES):
            return (GEX_GAMEPAD_PID_BASE if match[1] else GEX_JOYSTICK_PID_BASE) + number
    return GEX_PRODUCT_ID


def gex_device_sort_key(device_id):
    """Numeric service order, keeping joystick and gamepad sequences separate."""
    pid = gex_product_id(device_id)
    return (0, pid) if pid != GEX_PRODUCT_ID else (1, str(device_id))


def service_snapshot(client):
    """Read every host device for management, including legacy and non-GEX IDs.

    In ``definitions`` and ``devices``, row["id"] is the service_device_id and
    row["name"] is only a display name. In ``profiles``, row["id"] is a shared
    profile_id. These are the bridge's wire field names, not interchangeable IDs.
    """
    definitions = client.list("/maestro_definitions")
    devices = client.list("/maestro_devices")
    return {"definitions": definitions, "devices": devices, "profiles": client.list("/maestro_profiles")}


def save_device_definition(client, definition, previous=None):
    """Save the editor's definition using the service's version 1 commands.

    Layout edits require recreation. If any step fails, restore the previous
    saved definition, including whether it was active. Never erase input maps.
    """
    device_id = definition["id"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", device_id):
        raise ValueError("Device ID must contain 1–64 letters, digits, underscores or hyphens")
    if not is_valid_gex_id(device_id):
        raise ValueError(f"GEX device IDs are 1-based (gex-1..gex-{GEX_MAX_DEVICES}); {device_id} is invalid")
    if not definition["name"].strip() or len(definition["name"]) > 128:
        raise ValueError("Device name must contain 1–128 characters")
    if previous is not None and previous["id"] != device_id:
        raise ValueError("An existing device's ID cannot be changed")

    def create(row):
        if row["kind"] == "custom":
            result = client.request(
                "/maestro_create_custom",
                row["id"],
                row["name"],
                row["buttons"],
                row["axes"],
                row["hats"],
                row.get("vendorId", (previous or {}).get("vendorId", GEX_VENDOR_ID)),
                (
                    gex_product_id(row["id"])
                    if re.fullmatch(r"gex-[1-9][0-9]*", row["id"])
                    else row.get("productId", (previous or {}).get("productId", GEX_PRODUCT_ID))
                ),
            )
        else:
            result = client.request("/maestro_create", row["id"], row["profileId"], row["name"])
        if not result:
            syslog.error(f"MAESTRO: failed to create device {row['id']}: {result.code}: {result.message}")
            # Older bridges forward HIDMaestro's exception as invalid_operation.
            if result.code == "identity_retained" or (
                result.code == "invalid_operation"
                and (result.message or "").startswith("Identity key '")
                and "is in use by a controller of this process." in result.message
            ):
                raise RuntimeError(
                    f"The Maestro bridge still holds the identity for {row['id']}. "
                    "Close applications using the virtual device, then restart the GEX Maestro Bridge "
                    "service on the host. This temporarily disconnects all its devices. "
                    "Refresh the device list before retrying."
                ) from result.error
            raise RuntimeError(f"Could not create {row['id']}: {result.message or result.code}") from result.error

        if not row["enabled"]:
            result = client.request("/maestro_remove", row["id"])
            if not result:
                syslog.error(f"MAESTRO: failed to remove device {row['id']}: {result.code}: {result.message}")
                return False
        return True

    layout_keys = ("kind", "profileId", "axes", "buttons", "hats")
    changed_layout = previous is not None and any(definition.get(k) != previous.get(k) for k in layout_keys)
    if previous is None:
        if not create(definition):
            return False
    elif changed_layout:
        result = client.request("/maestro_delete", device_id)
        if not result:
            syslog.error(f"MAESTRO: failed to delete device {device_id}: {result.code}: {result.message}")
            return False
        try:
            if not create(definition):
                return False
        except Exception as error:
            try:
                # A failed create may still have saved a definition (e.g. a
                # later deactivate failed). Clear that ID before restoring.
                if any(d["id"] == device_id for d in client.list("/maestro_definitions")):
                    client.request("/maestro_delete", device_id).raise_for_error()
                if not create(previous):
                    return False
            except Exception as restore_error:
                raise RuntimeError(f"{error}. Restoring the previous device also failed: {restore_error}") from error
            raise RuntimeError(f"{error}. The previous device definition was restored.") from error
    else:
        if definition["name"] != previous["name"]:
            result = client.request("/maestro_rename", device_id, definition["name"])
            if not result:
                syslog.error(f"MAESTRO: failed to rename device {device_id}: {result.code}: {result.message}")
                return False
        if definition["enabled"] != previous["enabled"]:
            result = client.request("/maestro_activate" if definition["enabled"] else "/maestro_remove", device_id)
            if not result:
                syslog.error(
                    f"MAESTRO: failed to change activation state for device {device_id}: {result.code}: {result.message}"
                )
                return False

    return True


@SingletonDecorator
class Maestro:
    connected_changed = Signal(bool)  # fires when the connection status changes (connection_state : bool)
    service_state_changed = Signal(
        bool
    )  # fires on /maestro_start (True) and /maestro_stop (False) from the bridge service

    def __init__(self):
        self._service_running = False  # last bridge state announced by the service
        self._output_used = False  # true if the running profile sent output to a Maestro device
        self._controller_map = {}  # holds index to MaestroController mapping [int] -> MaestroController
        self._name_map = {}  # holds lower case controller names to the controller value [str] -> MaestroController
        self._device_map = {}  # holds dinput DeviceSummary map for the Maestro devices [index] -> DeviceSummary
        self._known_service_devices = None  # authoritative saved definitions, keyed by endpoint/device identity
        self._active_service_devices = {}
        self._native_gamepad_inputs = []
        self._buffer_map = {}
        self._lock = threading.RLock()
        self._sync_lock = threading.Lock()
        self._sync_worker = None
        self._stopping = threading.Event()
        self._dirty = False
        self._client = None
        self._version: str = None  # bridge version
        self._initialized = False
        self._shutdown_connected = False
        self._local_service = True
        self._last_hid_order_report = None
        self._default_devices_prompted = (
            False  # flag that tracks if the user should be prompted for default devices if no maestro devices are found
        )
        self._no_connection_warning_issued = False  # flag to issue log file warnings on initial connect

        # the connection data is stored in our config
        config = gremlin.config.Configuration()
        self._vjoy_installed_on_start = getattr(config, "vjoy_installed", False)
        if self._vjoy_installed_on_start:
            syslog.info("MAESTRO: skipping startup connection because vJoy is installed")
            return

        if not config.maestro_enabled:
            syslog.info("MAESTRO: disabled")
            return

        if not config.maestro_configured:
            # assume local host
            config.maestro_use_localhost = True
            config.maestro_configured = self.discover()

        try:
            self.connect()
            self.LoadActiveControllers()
            self.populateDeviceList()
            self.sync(force=True, inputs_scanned=True)
            syslog.info(f"MAESTRO: connected to Maestro Bridge service {len(self._controller_map)} managed controllers")
        except (OSError, RuntimeError, ValueError, IndexError) as error:
            syslog.error("MAESTRO: could not initialize Maestro Bridge service: %s", error)
            if self.client is not None:
                self.client.close()
                self._client = None
            self._initialized = False

    def discover(self) -> bool:
        """discover maestro service

        Returns:
            bool: True if the Maestro service was discovered, False otherwise.
            The data will be in the config for maestro objects

        """
        self.disconnect()
        found = False
        syslog.info("MAESTRO: automatic connection lookup...")
        result = self._check_localhost_connect()
        config = gremlin.config.Configuration()
        if result:
            # connected on local host
            found = True
            syslog.info("MAESTRO: connected on localhost")
            config.maestro_use_localhost = True

        else:
            # check other connections

            port = config.maestro_osc_port  # send port
            if port:
                # attempt to scan the local subnet to find the instance
                host = self.scan(network_str="0.0.0.0/0", port=port)
                if host:
                    # found it
                    reply_host = config.maestro_osc_reply_host
                    reply_port = config.maestro_osc_reply_port
                    result = self._connect(host, port, reply_host, reply_port, False)
                    if result:
                        syslog.info(f"MAESTRO: connected to Maestro service at {host}:{port}")
                        config.maestro_osc_host = host
                        found = True
                        config.maestro_use_localhost = (
                            False  # indicate not in local host mode if a remote client was found
                        )
        if found:
            # reconnect
            self.connect()
        return found

    def isServiceRunning(self) -> bool:
        """Check if the local Windows Maestro bridge service is running.

        Returns:
            bool: True if the Maestro service is running, False otherwise.
        """
        try:
            return psutil.win_service_get("GEXMaestroBridgeService").status() == "running"
        except psutil.NoSuchProcess, psutil.AccessDenied, OSError:
            return False

    def _check_localhost_connect(self) -> bool:
        """Check localhost and release temporary reply sockets before discovery."""
        localhost = "127.0.0.1"
        client = self.client
        temporary = client is None
        try:
            if temporary:
                config = gremlin.config.Configuration()
                client = MaestroOscClient(
                    localhost,
                    port=config.maestro_osc_port,
                    reply_host=localhost,
                    reply_port=config.maestro_osc_reply_port,
                )
            # send a ping
            result = client.request("/maestro_ping", timeout=1.0, attempts=1)
            return bool(result) and list(result.args)[:2] == ["MaestroOscService", 1]
        except OSError, RuntimeError, ValueError, TimeoutError:
            return False
        finally:
            if temporary and client is not None:
                client.close()

    @property
    def client(self):
        """mastro client interface"""
        return self._client

    @staticmethod
    def _joystick_id(index):
        return f"gex-{index + 1}"

    @staticmethod
    def _gamepad_id(index):
        return f"gex-gp-{index + 1}"

    def _next_controller_id(self, gamepad=False):
        """Choose a name independently of Gremlin slots, including unattached and inactive devices."""
        with self._lock:
            existing_ids = {controller.id for controller in self._controller_map.values()}
        for address in ("/maestro_definitions", "/maestro_devices"):
            existing_ids.update(row["id"] for row in self.client.list(address))
        make_id = self._gamepad_id if gamepad else self._joystick_id
        limit = MAX_GAMEPADS if gamepad else GEX_MAX_DEVICES
        for index in range(limit):
            device_id = make_id(index)
            if device_id not in existing_ids:
                return device_id
        raise RuntimeError(f"All {limit} GEX {'gamepad' if gamepad else 'joystick'} names are in use")

    @classmethod
    def _service_index(cls, device_id):
        """0-based slot for a 1-based GEX joystick or gamepad id, else None."""
        match = _GEX_ID_PATTERN.fullmatch(str(device_id))
        if match is None or not is_valid_gex_id(device_id):
            return None
        return int(match.group(1)) - 1

    @staticmethod
    def _assign_controller_slots(preferences):
        """Give each full service ID a distinct slot, retaining valid assignments."""
        if len(preferences) > GEX_MAX_DEVICES:
            raise RuntimeError(f"At most {GEX_MAX_DEVICES} Maestro targets can be attached.")
        assigned = {}
        occupied = set()
        for device_id, index in preferences.items():
            if type(index) is int and 0 <= index < GEX_MAX_DEVICES and index not in occupied:
                assigned[device_id] = index
                occupied.add(index)
        available = iter(index for index in range(GEX_MAX_DEVICES) if index not in occupied)
        for device_id in preferences:
            if device_id not in assigned:
                assigned[device_id] = next(available)
        return assigned

    def _controller_slot(self, device_id, preferred=None):
        """Reserve an existing or free slot without replacing another service ID."""
        with self._lock:
            preferences = {controller.id: controller.index for controller in self._controller_map.values()}
            preferences.setdefault(device_id, self._service_index(device_id) if preferred is None else preferred)
            return self._assign_controller_slots(preferences)[device_id]

    @property
    def initialized(self):
        return self._initialized

    @property
    def enabled(self):
        return self.initialized and gremlin.config.Configuration().maestro_enabled

    def ping(self) -> bool:
        """Ping through the connection handshake, which supplies a request ID."""
        return bool(self.connect())

    def getCapabilities(self, service_device_id: str) -> MaestroProfileInfo | None:
        """Query one service device, retaining its ID separately from the payload's profile ID."""
        if not self.initialized or self.client is None:
            return None
        result = self.client.request("/maestro_capabilities", service_device_id)
        if not result or not isinstance(result.data, dict):
            syslog.error(
                "MAESTRO: capabilities request failed for %s: %s: %s", service_device_id, result.code, result.message
            )
            return None
        try:
            return MaestroProfileInfo.from_dict(result.data, service_device_id)
        except RuntimeError, ValueError, KeyError:
            syslog.exception("MAESTRO: invalid capabilities for %s", service_device_id)
            return None

    def getAllCapabilities(self) -> dict:
        """Return {device id: MaestroProfileInfo} for every known Maestro device (active devices and saved definitions)."""
        result = {}
        if not self.initialized or self.client is None:
            return result
        try:
            ids = {d["id"] for d in self.client.list("/maestro_devices")}
            ids.update(d["id"] for d in self.client.list("/maestro_definitions"))
        except OSError, RuntimeError, ValueError, TimeoutError:
            syslog.exception("MAESTRO: unable to list devices for capabilities")
            return result
        for device_id in sorted(ids):
            if not is_valid_gex_id(device_id):
                continue
            caps = self.getCapabilities(device_id)
            if caps is not None:
                result[device_id] = caps
        return result

    def getJoystickCount(self, force=False) -> int:
        """Return the number of currently connected joystick devices.
        :param force: If True, force a fresh count instead of using the cached controller map.
        """

        if self._controller_map and not force:
            # get number of currently assigned gamepad controllers - that could be Maestro joysticks or our custom joysticks
            return sum(1 for c in self._controller_map.values() if c.kind in ("joystick", "custom"))

        if not self.initialized or self.client is None:
            return 0
        try:
            ids = {d["id"] for d in self.client.list("/maestro_devices")}
        except OSError, RuntimeError, ValueError, TimeoutError:
            syslog.exception("MAESTRO: unable to list devices for joystick count")
            return 0
        count = 0
        for device_id in sorted(ids):
            if not is_valid_gex_id(device_id):
                continue
            caps = self.getCapabilities(device_id)
            if caps is not None and caps.kind in ("joystick", "custom"):
                count += 1
        return count

    def getGamepadCount(self, force=False) -> int:
        """Return the number of currently connected gamepad devices.
        :param force: If True, force a fresh count instead of using the cached controller map.
        """

        if self._controller_map and not force:
            # get number of currently assigned gamepad controllers
            return sum(1 for c in self._controller_map.values() if c.kind == "gamepad")

        if not self.initialized or self.client is None:
            return 0
        try:
            ids = {d["id"] for d in self.client.list("/maestro_devices")}
        except OSError, RuntimeError, ValueError, TimeoutError:
            syslog.exception("MAESTRO: unable to list devices for gamepad count")
            return 0
        count = 0
        for device_id in sorted(ids):
            if not is_valid_gex_id(device_id):
                continue
            caps = self.getCapabilities(device_id)
            if caps is not None and caps.kind == "gamepad":
                count += 1
        return count

    def connected(self) -> bool:
        """Check the existing client with a service/protocol ping (up to one second)."""
        with self._lock:
            if not self._initialized or self.client is None:
                return False
            result = self.client.request("/maestro_ping", timeout=1.0, attempts=1)
            if not result or list(result.args)[:2] != ["MaestroOscService", 1]:
                return False
            self._version = result.args[2] if len(result.args) > 2 else None
            return True

    def testConnection(self) -> bool:
        """Test the connection to the Maestro service."""
        if not self.connected():
            result = self.connect()
            if not result:
                return False
        return True

    def scan(self, network_str, port, max_threads=100):
        """Scan the specified network for Maestro services on the given port."""
        from gremlin import network

        config = gremlin.config.Configuration()
        possible_hosts = network.scan_local_network(port, max_threads, reply_port=config.maestro_osc_reply_port)
        # see if the host is a maestro port host
        for host in possible_hosts:
            # A failed candidate must not recursively launch another scan.
            result = self._connect(host=host, port=port)
            if result:
                syslog.info(f"MAESTRO: SCAN: Found Maestro service on {host}:{port}")
                return host
        return None

    def connect(self, host=None, port=None, reply_host=None, reply_port=None, throw_on_error=False):
        """Connect to the Maestro service

        :param host: The host to connect to.
        :param port: The port to connect to.
        :param reply_host: The reply host to use.
        :param reply_port: The reply port to use.
        :param throw_on_error: Whether to raise an exception on error.

        :returns: MaestroOscClient instance if the connection is successful, None otherwise.


        """

        # only connect if not already connected
        if self.connected():
            return

        # Resolve defaults here as well as in _connect: its local assignments
        # do not update the arguments used by the fallback scan below.
        if port is None:
            port = gremlin.config.Configuration().maestro_osc_port
        if type(port) is not int or not 1 <= port <= 65535:
            message = f"Maestro port must be an integer from 1 to 65535, got {port!r}"
            if throw_on_error:
                raise ValueError(message)
            syslog.error(f"MAESTRO: {message}")
            return None
        result = self._connect(host, port, reply_host, reply_port, throw_on_error)

        if result:
            syslog.info("MAESTRO: Connected")

            # check names are sequential for gex devices for automatic failover
            self.ensureControllerValid()
        else:
            if not self._no_connection_warning_issued:
                syslog.info("MAESTRO: not found ")
                self._no_connection_warning_issued = True

        return result

    def _connect(self, host=None, port=None, reply_host=None, reply_port=None, throw_on_error=False):
        """Connect or retest the shared transport used by output and the dialog.

        :param host: The host to connect to.
        :param port: The port to connect to.
        :param reply_host: The reply host to use.
        :param reply_port: The reply port to use.
        :param throw_on_error: Whether to raise an exception on error.
        :returns: MaestroOscClient instance if the connection is successful, None otherwise.

        """

        config = gremlin.config.Configuration()
        if host is None:
            host = config.maestro_osc_host
        if port is None:
            port = config.maestro_osc_port
        if reply_host is None:
            reply_host = config.maestro_osc_reply_host
        if reply_port is None:
            reply_port = config.maestro_osc_reply_port
        if host is None:
            syslog.error("MAESTRO: host is not specified")
            return None
        if port is None:
            syslog.error("MAESTRO: port is not specified")
            return None
        if reply_host is None:
            syslog.error("MAESTRO: reply host is not specified")
            return None
        if reply_port is None:
            syslog.error("MAESTRO: reply port is not specified")
            return None

        try:
            settings = (socket.gethostbyname(host), port, reply_host, reply_port)
        except socket.error as e:  # noqa: UP024
            syslog.error(f"MAESTRO: Failed to resolve host {host}: {e}")
            if throw_on_error:
                raise
            return None
        with self._lock:
            if self.client is not None and getattr(self, "_connection_settings", None) != settings:
                self._handle_shutdown()
                self._controller_map.clear()
                self._device_map.clear()
                self._buffer_map.clear()
                self._known_service_devices = None
                self._active_service_devices.clear()
                self._version = None
                self._native_gamepad_inputs.clear()
                from gremlin import joystick_handling

                joystick_handling.set_maestro_devices([])
            if self._client is None:
                self._client = MaestroOscClient(*settings)
                self._client.service_callback = self._handle_service_state
            try:
                pong = self._client.request(
                    "/maestro_ping", timeout=1.0, attempts=2
                ).raise_for_error()  # @IgnoreException
                if list(pong.args)[:2] != ["MaestroOscService", 1]:
                    raise RuntimeError(f"Unsupported Maestro service/protocol: {list(pong.args)}")
            except Exception:
                self._client.close()
                self._client = None
                self._initialized = False
                if throw_on_error:
                    raise
                return None
            self._version = pong.args[2] if len(pong.args) > 2 else None
            self._connection_settings = settings
            self._local_service = settings[0].startswith("127.") or settings[0] == "0.0.0.0"
            if not self._local_service:
                try:
                    self._local_service = settings[0] in socket.gethostbyname_ex(socket.gethostname())[2]
                except OSError:
                    pass
            self._stopping.clear()
            self._initialized = True
            self._service_running = True
            self.connected_changed.emit(True)
            syslog.info(f"MAESTRO: connected to bridge service {self._version or '(please update the bridge service)'}")
            if not self._shutdown_connected:
                from gremlin import event_handler

                event_handler.EventListener().shutdown.connect(self._handle_shutdown)
                self._shutdown_connected = True
            return pong

    @property
    def service_running(self) -> bool:
        """true if the bridge service last announced /maestro_start (or answered a ping) and has not stopped since"""
        return self._service_running

    @property
    def version(self) -> str:
        """returns the version of the Maestro service"""
        return self._version

    def markOutputUsed(self):
        """flags that the running profile is sending output to a Maestro device"""
        self._output_used = True

    def resetOutputUsage(self):
        """clears the output usage flag (called when a profile starts)"""
        self._output_used = False

    def _handle_service_state(self, running: bool):
        """handles /maestro_start and /maestro_stop messages from the bridge (receiver thread)"""
        self._service_running = running
        if running:
            syslog.info("MAESTRO: bridge service started")
        else:
            import gremlin.shared_state

            if gremlin.shared_state.is_running and self._output_used:
                syslog.warning(
                    "MAESTRO: bridge service stopped while the active profile is using Maestro devices - output is unavailable"
                )
            else:
                syslog.info("MAESTRO: bridge service stopped")
        self.service_state_changed.emit(running)
        if running and self._initialized:
            # the service restarted: its controllers must be restored
            self.refreshDevices()

    def ensureConnected(self):
        if not self._initialized:
            result = self.connect(throw_on_error=False)
            return result is not None
        return True

    def disconnect(self):
        if self.client is not None:
            self._handle_shutdown()

    def _handle_shutdown(self):
        self._stopping.set()
        with self._lock:
            if self.client is None:
                return
            # The service outlives GEX. Finish in-flight writes before resetting
            # controls, and retain definitions for the next GEX session.
            try:
                for controller in list(self._controller_map.values()):
                    result = self.client.request("/maestro_reset", controller.id, timeout=0.3, attempts=1)
                    if not result:
                        syslog.warning("MAESTRO: reset on shutdown failed: %s", result.message)
            finally:
                self.client.close()
                self._client = None
                self._initialized = False
                self._service_running = False
                self.connected_changed.emit(False)

    def _cache_controller(self, info, definition, index=None) -> MaestroController:
        if index is None:
            index = self._controller_slot(info["id"])
        capabilities = self.client.request("/maestro_capabilities", info["id"]).raise_for_error().data
        state = self.client.request("/maestro_state", info["id"]).raise_for_error().data
        axes = tuple(capabilities["axes"])
        custom = definition["kind"] == "custom"
        buttons = definition["buttons"] if custom else capabilities.get("addressableButtons", 32)
        hats = definition["hats"] if custom else capabilities.get("hatCount", 1)
        profile_id = info.get("profileId") or definition.get("profileId") or ""
        name = info["name"]
        if profile_id == RAIL_PROFILE_ID and name == info["id"] and name != RAIL_PROFILE_ID:
            name = f"{RAIL_PROFILE_ID} ({name})"
        controller = MaestroController(
            index=index,
            id=info["id"],
            name=name,
            profile_id=profile_id,
            axis_count=len(axes),
            button_count=buttons,
            hat_count=hats,
            profile=SimpleNamespace(ProductId=capabilities["productId"], VendorId=capabilities["vendorId"]),
            axis_names=axes,
            kind=definition["kind"],
            profile_type=capabilities.get("type") or "",
            host=self.client.host,
            port=self.client.port,
            identity_key=info.get("identityKey"),
            instance_token=info.get("instanceToken"),
            hid_parent_id_prefix=info.get("hidParentIdPrefix"),
        )
        with self._lock:
            self._controller_map[index] = controller
            self._buffer_map[index] = self._neutral_buffer(controller)
            for axis, name in enumerate(axes, 1):
                self._set_axis(index, axis, state["axes"].get(name, 0.5) * 2 - 1)
            pressed = state.get("pressedButtons")
            if pressed is None:
                pressed = [b for b in range(1, buttons + 1) if state["buttons"] & (1 << (b - 1))]
            for button in pressed:
                self._set_button(index, button, True)
            positions = state.get("hats") or ([state["hat"]] if hats else [])
            for hat, position in enumerate(positions, 1):
                self._set_hat(index, hat, position)
            self._dirty = True
        return controller

    def LoadActiveControllers(self, device_map=None, *, snapshot=None):
        """Attach selected active definitions without recreating hardware."""
        if not self.initialized:
            return
        config = gremlin.config.Configuration()
        if device_map is None:
            device_map = config.maestro_device_map
        if snapshot is None:
            snapshot = {
                "definitions": self.client.list("/maestro_definitions"),
                "devices": self.client.list("/maestro_devices"),
            }
        definitions = {d["id"]: d for d in snapshot["definitions"] if is_valid_gex_id(d["id"])}
        host_devices = {d["id"]: d for d in snapshot["devices"]}

        devices = {}
        for info in host_devices.values():
            if not is_valid_gex_id(info["id"]):
                syslog.warning("MAESTRO: ignoring 0-based GEX device %s", info["id"])
                continue
            if info["id"] in definitions:
                devices[info["id"]] = info
        if device_map is None:
            with self._lock:
                previous = {controller.id: controller.index for controller in self._controller_map.values()}
            preferences = {
                device_id: index
                for device_id, index in previous.items()
                if device_id in devices and self._service_index(device_id) is not None
            }
            preferences.update(
                {
                    device_id: self._service_index(device_id)
                    for device_id in sorted(devices, key=gex_device_sort_key)
                    if device_id not in preferences and self._service_index(device_id) is not None
                }
            )
        else:
            preferences = device_map
        slots = self._assign_controller_slots(preferences)
        if device_map is not None and slots != device_map:
            device_map.update(slots)
            if device_map is config.maestro_device_map:
                config.save()
        active = {}
        name_map = {}
        for device_id, info in devices.items():
            if device_id in slots:
                index = slots[device_id]
                controller = self._cache_controller(info, definitions[info["id"]], index)
                active[controller.index] = controller
                name_map[controller.name.casefold()] = controller
        with self._lock:
            self._controller_map = active
            self._active_service_devices = host_devices
            rail_device = next(
                (
                    device_id
                    for device_id in sorted(devices, key=gex_device_sort_key)
                    if devices[device_id].get("profileId") == RAIL_PROFILE_ID
                ),
                None,
            )
            self.client.rail_device_id = rail_device
            self._known_service_devices = {
                f"maestro://{self.client.host}:{self.client.port}/{device_id}": dict(
                    definition, active=device_id in host_devices
                )
                for device_id, definition in definitions.items()
            }
            previous_devices = {d.data.get("maestro_key"): d for d in self._device_map.values()}
            self._device_map = {
                index: previous_devices[controller.key]
                for index, controller in active.items()
                if controller.key in previous_devices
            }
            self._buffer_map = {i: b for i, b in self._buffer_map.items() if i in active}
            self._name_map = name_map
            self._dirty = True

    def hasControllerName(self, name: str) -> bool:
        """Check if a controller with the given name exists in the current controller map."""
        with self._lock:
            name = name.casefold()
            return any(c.name.casefold() == name for c in self._controller_map.values())

    def offerDefaultJoysticks(self, parent=None) -> bool:
        """Offer initial devices on the UI thread, before a profile is loaded."""
        config = gremlin.config.Configuration()
        if self._vjoy_installed_on_start or not config.maestro_enabled or self._default_devices_prompted:
            # already prompted or not applicable
            return False
        try:
            if not self.ensureConnected():
                return False
            existing_ids = {
                row["id"]
                for address in ("/maestro_definitions", "/maestro_devices")
                for row in self.client.list(address)
            }
        except OSError, RuntimeError, ValueError, TimeoutError:
            syslog.exception("MAESTRO: unable to check default joystick devices")
            return False
        if any(self._joystick_id(index) in existing_ids for index in range(4)):
            return False

        # A cancelled offer should not interrupt subsequent profile loads.
        self._default_devices_prompted = True
        dialog = MaestroDefaultDevicesDialog(parent=parent)
        try:
            if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return False
            self.createDefaultJoysticks(dialog.device_count)
            return True
        except (OSError, RuntimeError, ValueError, TimeoutError) as error:
            syslog.exception("MAESTRO: unable to create default joysticks")
            MessageBoxWarning(
                title="Maestro device creation failed",
                prompt=str(error),
                informative_text="You can manage Maestro devices later from Tools > Maestro Devices.",
                parent=parent,
            )
            return False
        finally:
            dialog.deleteLater()

    def offerProfileDevices(self, filename, parent=None) -> tuple[int, ...]:
        """Offer to provision the missing bridge targets before profile parsing."""
        from lxml import etree

        from gremlin import profile
        from gremlin.device_remap import maestro_profile_slots, vjoy_references

        config = gremlin.config.Configuration()
        if not config.maestro_enabled:
            return ()
        try:
            parser = etree.XMLParser(resolve_entities=False, remove_comments=True)
            root = profile.parse_profile_xml(filename, parser).getroot()
            slots = maestro_profile_slots(root, GEX_MAX_DEVICES)
            fallback_ids = vjoy_references(root) if not config.vjoy_installed and config.virtual_output_failover else {}
        except (OSError, ValueError, etree.XMLSyntaxError):
            return ()  # The profile loader reports unreadable files.

        if not (slots or fallback_ids):
            return ()

        return self._offerRequiredDevices(slots, fallback_ids, parent)

    def offerMergeOutputs(self, names, parent=None):
        """Confirm and attach only the service IDs selected for this merge."""
        requested = tuple(dict.fromkeys(names))
        if not requested or not gremlin.config.Configuration().maestro_enabled:
            return {}
        self._offerRequiredDevices({}, {}, parent, requested=requested)
        self.waitForProfileInputDiscovery()
        with self._lock:
            slots = {c.id: c.index for c in self._controller_map.values() if c.id in requested}
        return {name: device for name, slot in slots.items()
                if (device := self.getDeviceAt(slot)) is not None and device.connected and not device.disabled}

    def _offerRequiredDevices(self, slots, fallback_ids, parent, *, requested=()):
        config = gremlin.config.Configuration()
        added = []
        try:
            if not self.ensureConnected():
                return ()
            with self._lock:
                attached = {c.id: c.index for c in self._controller_map.values()}
            attached_slots = set(attached.values())
            if not requested and attached_slots.issuperset(slots) and all(self._joystick_id(i - 1) in attached for i in fallback_ids):
                return ()

            active = {row["id"] for row in self.client.list("/maestro_devices")}
            defined = {row["id"] for row in self.client.list("/maestro_definitions")}
            previous_map = config.maestro_device_map
            selection = {**(previous_map or {}), **attached}
            occupied = {slot: name for name, slot in selection.items()}
            missing = {}
            reserved = active | defined | set(selection) | set(slots.values())
            reserved.update(self._joystick_id(i - 1) for i in fallback_ids)
            for slot, saved_name in sorted(slots.items()):
                if slot in attached_slots:
                    continue
                name = saved_name if self._service_index(saved_name) is not None else occupied.get(slot, self._joystick_id(slot))
                if not saved_name and (selection.get(name, slot) != slot or name in missing):
                    name = next((self._joystick_id(i) for i in range(GEX_MAX_DEVICES) if self._joystick_id(i) not in reserved), None)
                if name and name not in missing and selection.get(name, slot) == slot and occupied.get(slot, name) == name:
                    missing[name] = slot
                    occupied[slot] = name
                    reserved.add(name)
            for index in sorted(fallback_ids):
                name = self._joystick_id(index - 1)
                if name in attached or name in missing:
                    continue
                slot = selection.get(name, index - 1)
                if name not in selection and occupied.get(slot, name) != name:
                    slot = next((i for i in range(16) if i not in occupied), None)
                if slot is not None:
                    missing[name] = slot
                    occupied[slot] = name
            for name in requested:
                if name in attached or name in missing:
                    continue
                preferred = self._service_index(name)
                if preferred is None:
                    raise ValueError(f"Invalid GEX service name {name}.")
                slot = selection.get(name, preferred)
                if occupied.get(slot, name) != name:
                    slot = next((i for i in range(GEX_MAX_DEVICES) if i not in occupied), None)
                if slot is None:
                    raise RuntimeError("No free GEX bridge slots. Remap to an existing output.")
                missing[name] = slot
                occupied[slot] = name
            if not missing:
                return ()

            dialog = MaestroProfileDevicesDialog(tuple(missing), parent=parent)
            try:
                if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                    return ()
            finally:
                dialog.deleteLater()

            listener = gremlin.event_handler.EventListener()
            listener.pushDeviceChangeSuppression()
            config.maestro_device_map = selection.copy()
            try:
                for name, slot in missing.items():
                    if name in defined and name not in active:
                        result = self.client.request("/maestro_activate", name).raise_for_error()
                        if not result:
                            raise RuntimeError(f"Could not activate {name}: {result.message}")
                    elif name not in active:
                        create = self.createGamepadController if name.startswith("gex-gp-") else self.createJoystickController
                        controller = create(name=name, at_index=slot, refresh=False)
                        if controller is None:
                            raise RuntimeError(f"Could not create {name}.")
                    selection[name] = slot
                    added.append(slot)
            finally:
                try:
                    config.maestro_device_map = selection if added else previous_map
                    config.save()
                    self.refreshDevices()
                finally:
                    listener.popDeviceChangeSuppression()
        except (OSError, RuntimeError, ValueError, TimeoutError) as error:
            syslog.exception("MAESTRO: unable to provision profile devices")
            MessageBoxWarning(
                title="Maestro devices unavailable",
                prompt=str(error),
                informative_text="You can manage Maestro devices from Tools > Maestro Devices.",
                parent=parent,
            )
        return tuple(added)

    def waitForProfileInputDiscovery(self):
        """Allow hot-plug discovery to publish native inputs before parsing."""
        with self._sync_lock:
            worker = self._sync_worker
        if worker is not None:
            worker.join(timeout=2)

    def createDefaultJoysticks(self, count: int) -> int:
        """Create missing gex-1..gex-N joysticks, preserving definitions and slots."""
        if type(count) is not int or not 1 <= count <= GEX_MAX_DEVICES:
            raise ValueError(f"Choose between 1 and {GEX_MAX_DEVICES} joysticks.")
        if not self.ensureConnected():
            raise RuntimeError("The Maestro bridge is not connected.")
        self.LoadActiveControllers()
        existing_ids = {
            row["id"] for address in ("/maestro_definitions", "/maestro_devices") for row in self.client.list(address)
        }
        missing_ids = [
            self._joystick_id(index) for index in range(count) if self._joystick_id(index) not in existing_ids
        ]
        config = gremlin.config.Configuration()
        previous_map = config.maestro_device_map
        device_map = (
            previous_map if previous_map is not None else {c.id: c.index for c in self._controller_map.values()}
        )
        occupied = set(device_map.values()) | set(self._controller_map)
        free_slots = [index for index in range(GEX_MAX_DEVICES) if index not in occupied]
        if len(missing_ids) > len(free_slots):
            raise RuntimeError(
                f"Only {len(free_slots)} Maestro slots are available. Choose fewer devices or change the selection in Tools > Maestro Devices."
            )
        if not missing_ids:
            return 0

        config.maestro_device_map = dict(device_map)
        created = 0
        listener = gremlin.event_handler.EventListener()
        listener.pushDeviceChangeSuppression()
        try:
            for device_id in missing_ids:
                preferred_slot = self._service_index(device_id)
                slot = preferred_slot if preferred_slot in free_slots else free_slots[0]
                free_slots.remove(slot)
                controller = self.createJoystickController(
                    name=device_id, axis_count=8, button_count=128, hat_count=4, at_index=slot
                )
                if controller is None:
                    raise RuntimeError(
                        f"Could not create {device_id}. Created {created} of {len(missing_ids)} missing joysticks."
                    )
                created += 1
            return created
        finally:
            try:
                if created:
                    config.maestro_device_count = count
                else:
                    config.maestro_device_map = previous_map
                config.save()
                # Publish even a partially successful batch before profile parsing.
                self.refreshDevices()
            finally:
                listener.popDeviceChangeSuppression()

    def createTestDevices(self) -> list[str]:
        """Create missing test IDs, preserving existing active and saved devices."""
        if not self.ensureConnected():
            raise RuntimeError("The Maestro bridge is not connected.")
        test_profiles = (
            ("logitech-wingman-formula-gp", "test-wingman"),
            ("saitek-x52", "test-saitek-x52"),
            ("thrustmaster-t16000m", "test-t16000m"),
        )
        occupied_service_ids = {
            row["id"] for address in ("/maestro_definitions", "/maestro_devices") for row in self.client.list(address)
        }
        missing_profiles = [
            (profile_id, f"{service_id_prefix}-1")
            for profile_id, service_id_prefix in test_profiles
            if f"{service_id_prefix}-1" not in occupied_service_ids
        ]
        if not missing_profiles:
            return []
        profiles_by_profile_id = {profile["id"]: profile for profile in self.client.list("/maestro_profiles")}
        unavailable = [
            profile_id
            for profile_id, _ in missing_profiles
            if not profiles_by_profile_id.get(profile_id, {}).get("deployable")
        ]
        if unavailable:
            raise RuntimeError("Maestro test profiles are missing or not deployable: " + ", ".join(unavailable))
        created_service_device_ids = []
        listener = gremlin.event_handler.EventListener()
        listener.pushDeviceChangeSuppression()
        try:
            for profile_id, service_device_id in missing_profiles:
                display_name = profiles_by_profile_id[profile_id]["name"]
                self.client.request("/maestro_create", service_device_id, profile_id, display_name).raise_for_error()
                created_service_device_ids.append(service_device_id)
                syslog.info(
                    f"MAESTRO: created test service device {service_device_id} from {profile_id}: {display_name}"
                )
            return created_service_device_ids
        finally:
            try:
                if created_service_device_ids:
                    self.refreshDevices()
            finally:
                listener.popDeviceChangeSuppression()

    def reset(self):
        """Reconnect saved active controllers and refresh DirectInput discovery."""
        if self.enabled:
            self.LoadActiveControllers()
            self.populateDeviceList()
            self.sync(force=True, inputs_scanned=True)

    def sync(self, force=False, *, inputs_scanned=False) -> bool:
        if not self.enabled or self._stopping.is_set() or not (self._dirty or force):
            return False
        with self._sync_lock:
            if self._sync_worker is not None:
                return False
            if not inputs_scanned:
                self.syncDinput()
            if not self._compare_list():
                self._dirty = False
                return False
            self._sync_worker = threading.Thread(
                target=self._sync_worker_runner, name="Maestro DirectInput sync", daemon=True
            )
            self._sync_worker.start()
            return True

    def _sync_worker_runner(self):
        try:
            deadline = time.monotonic() + 20
            while not self._stopping.is_set():
                self.syncDinput()
                if not self._compare_list():
                    self._dirty = False
                    if gremlin.event_handler.EventListener().deferDeviceChanges():
                        return
                    self.populateDeviceList(inputs_scanned=True)
                    gremlin.util.InvokeUiMethod(lambda: gremlin.joystick_handling.joystick_devices_initialization())
                    return
                if time.monotonic() >= deadline:
                    config = gremlin.config.Configuration()
                    if config.verbose_mode_maestro:
                        with self._lock:
                            missing = [
                                f"{controller.id} ({controller.name})"
                                for index, controller in self._controller_map.items()
                                if controller.profile_id != RAIL_PROFILE_ID
                                and (index not in self._device_map or not self._device_map[index].input_enabled)
                            ]
                        syslog.warning(
                            f"MAESTRO: DirectInput discovery timed out; no native input match for: {', '.join(missing)}."
                        )
                    return
                self._stopping.wait(0.2)
        except Exception:
            syslog.exception("MAESTRO: DirectInput synchronization failed")
        finally:
            with self._sync_lock:
                self._sync_worker = None

    def _compare_list(self) -> bool:
        """Wait for native input discovery; HID order separately gates failover."""
        with self._lock:
            if not self._local_service:
                return False
            return any(
                controller.profile_id != RAIL_PROFILE_ID
                and (index not in self._device_map or not self._device_map[index].input_enabled)
                for index, controller in self._controller_map.items()
            )

    def _scan_hid_order(self):
        """Correlate actual HID paths to bridge instance tokens, not transport slots."""
        verbose = gremlin.config.Configuration().verbose_mode_maestro
        with self._lock:
            definitions = self._known_service_devices or {}
            controllers = [
                controller
                for controller in self._controller_map.values()
                if getattr(controller, "instance_token", None)
                and re.fullmatch(r"gex-[1-9][0-9]*", controller.id)
                and is_valid_gex_id(controller.id)
            ]
        if not self._local_service or not controllers:
            return
        from gremlin.maestro_identity import inspect_hid_order, joystick_number

        scan_error = None
        try:
            from gremlin.hid import enumerate_devices

            # Unselected bridge devices still occupy positions in Windows.
            identities = self.client.list("/maestro_devices")
            endpoint = f"maestro://{self.client.host}:{self.client.port}"
            joystick_definitions = [
                definitions.get(f"{endpoint}/{row['id']}", {})
                for row in identities if joystick_number(row.get("id")) is not None
            ]
            if not joystick_definitions:
                rows = []
            elif all(d.get("kind") == "custom" and d.get("vendorId") == GEX_VENDOR_ID for d in joystick_definitions):
                # A single filtered scan preserves the relative order of these controllers.
                rows = enumerate_devices(GEX_VENDOR_ID)
            else:
                rows = enumerate_devices()
        except (OSError, RuntimeError, TimeoutError, ValueError) as error:
            scan_error = str(error)
            identities = [{"id": c.id, "instanceToken": c.instance_token} for c in controllers]
            rows = []
        report = inspect_hid_order(identities, rows)
        with self._lock:
            for controller in controllers:
                match = report["devices"].get(controller.id, {})
                controller.hid_path = match.get("path")
                controller.hid_index = match.get("hid_index")
                controller.windows_order = match.get("windows_order")
                # Missing/pending HID identities must not reuse an earlier
                # successful scan or permit an unverified automatic alias.
                controller.hid_order_valid = report["verified"] and controller.id in report["devices"]
                device = self._device_map.get(controller.index)
                if device is not None and device.data.get("maestro_key") == controller.key:
                    device.data.update(
                        maestro_hid_path=controller.hid_path,
                        maestro_hid_index=controller.hid_index,
                        maestro_windows_order=controller.windows_order,
                        maestro_hid_order_valid=controller.hid_order_valid,
                    )
            if verbose:
                syslog.info(f"MAESTRO: HID order scan report: {report}")
        signature = (
            tuple(report["order"]),
            tuple(report["expected_order"]),
            report["verified"],
            bool(report["ambiguous"]),
            scan_error,
        )
        changed = signature != self._last_hid_order_report
        self._last_hid_order_report = signature
        if changed:
            from gremlin import joystick_handling

            joystick_handling._output_targets.clear()
        if changed and scan_error:
            syslog.warning(
                f"MAESTRO: unable to verify Windows HID order; automatic vJoy failover is unavailable: {scan_error}"
            )
        elif changed and (report["mismatch"] or report["ambiguous"]):
            syslog.error(
                f"MAESTRO: Windows HID order {report['order']} does not match {report['expected_order']}; automatic vJoy failover is unavailable. "
                "Use the updated bridge to recreate controllers with ordered identities."
            )
        elif changed and report["verified"] and verbose:
            syslog.info(f"MAESTRO: Windows HID order verified: {', '.join(report['order'])}")

    def syncDinput(self):
        """Match native instance identities before cached GUIDs and display names."""
        if self._stopping.is_set() or getattr(getattr(gremlin, "shared_state", None), "terminating", False):
            return
        if not self._local_service:
            with self._lock:
                if self._stopping.is_set() or getattr(getattr(gremlin, "shared_state", None), "terminating", False):
                    return
                self._device_map.clear()
                self._native_gamepad_inputs = []
                for controller in self._controller_map.values():
                    controller.native_guids = ()
            return
        self._scan_hid_order()
        if self._stopping.is_set() or getattr(getattr(gremlin, "shared_state", None), "terminating", False):
            return
        devices = dinput.DILL.getDevices()
        with self._lock:
            if self._stopping.is_set() or getattr(getattr(gremlin, "shared_state", None), "terminating", False):
                return
            owners = {c.key: c for c in self._controller_map.values()}
            for row in self._active_service_devices.values():
                if not is_valid_gex_id(row["id"]):
                    continue
                key = f"maestro://{self.client.host}:{self.client.port}/{row['id']}"
                definition = (self._known_service_devices or {}).get(key, {})
                if key in owners or not (
                    definition.get("kind") == "gamepad" or str(row.get("type", "")).casefold() == "gamepad"
                ):
                    continue
                profile = row.get("maestroProfile") or {}
                owners[key] = SimpleNamespace(
                    key=key,
                    id=row["id"],
                    name=row["name"],
                    instance_token=row.get("instanceToken"),
                    identity_key=row.get("identityKey"),
                    profile=SimpleNamespace(
                        VendorId=profile.get("vendorId", row.get("vendorId", -1)),
                        ProductId=profile.get("productId", row.get("productId", -1)),
                    ),
                )
        if self._stopping.is_set() or getattr(getattr(gremlin, "shared_state", None), "terminating", False):
            return
        identities = {}
        if owners:
            read_identities = getattr(dinput.DILL, "get_device_identities", None)
            if read_identities is not None:
                try:
                    identities = read_identities([d.device_guid for d in devices])
                except OSError, RuntimeError:
                    syslog.exception("MAESTRO: unable to read native gamepad identities")
        from gremlin.maestro_identity import instance_token_for_key, matches_instance

        def native_identity(device):
            return identities.get(str(device.device_guid).strip("{}").replace("-", "").casefold(), {})

        def native_container(device):
            return str(native_identity(device).get("container_id") or "").strip("{}").casefold()

        def native_priority(device, owner):
            return (
                device.vendor_id != owner.profile.VendorId or device.product_id != owner.profile.ProductId,
                str(device.device_guid),
            )

        with self._lock:
            if self._stopping.is_set() or getattr(getattr(gremlin, "shared_state", None), "terminating", False):
                return
            mapped = {}
            claimed_guids = set()
            candidates_by_index = {}
            identity_groups = {}
            for key, owner in owners.items():
                product_id = gex_product_id(owner.id)
                if (owner.profile.VendorId == GEX_VENDOR_ID and product_id != GEX_PRODUCT_ID
                        and owner.profile.ProductId == product_id):
                    # Updated GEX products uniquely identify a controller. All
                    # native GUIDs for that VID/PID belong to the same device,
                    # even if Windows still reports stale names or tokens.
                    identity_groups[key] = [d for d in devices
                                            if (d.vendor_id, d.product_id) == (GEX_VENDOR_ID, product_id)]
                    continue
                if owner.instance_token:
                    identity_groups[key] = [
                        d for d in devices if matches_instance(native_identity(d), owner.instance_token)
                    ]
                else:
                    # GEX service keys predate the OSC identity fields.
                    # Recover that exact SDK identity before falling back to names.
                    legacy_key = owner.identity_key or "MaestroOscService:" + owner.id
                    token = instance_token_for_key(legacy_key)
                    identity_groups[key] = [d for d in devices if matches_instance(native_identity(d), token)]
                    if identity_groups[key]:
                        continue
                    # Older bridges omit the token. Require a uniquely named
                    # Maestro container, rather than merging unrelated controllers.
                    containers = {
                        native_container(d)
                        for d in devices
                        if d.name == owner.name
                        and d.vendor_id == owner.profile.VendorId
                        and d.product_id == owner.profile.ProductId
                    }
                    containers = {value for value in containers if value.startswith("48494430-4d41-4553-")}
                    identity_groups[key] = (
                        [d for d in devices if native_container(d) in containers] if len(containers) == 1 else []
                    )
            # Never claim an interface whose identity matches multiple owners.
            ambiguous_guids = {
                d.device_guid for d in devices if sum(d in group for group in identity_groups.values()) > 1
            }
            verified_owners = {
                d.device_guid: key
                for key, group in identity_groups.items()
                for d in group
                if d.device_guid not in ambiguous_guids
            }
            for index, controller in self._controller_map.items():
                if controller.profile_id == RAIL_PROFILE_ID:
                    # The cab is a raw HID collection. Use the bridge's layout
                    # and identity even if a matching joystick is enumerated.
                    candidates_by_index[index] = []
                    controller.native_guids = ()
                    continue
                verified = [d for d in identity_groups.get(controller.key, []) if d.device_guid not in ambiguous_guids]
                controller.native_guids = tuple(d.device_guid for d in verified)
                candidates = [
                    d
                    for d in devices
                    if d.vendor_id == controller.profile.VendorId
                    and d.product_id == controller.profile.ProductId
                    and d.device_guid not in ambiguous_guids
                    and verified_owners.get(d.device_guid, controller.key) == controller.key
                    and not (native_identity(d) and d not in verified)
                    and (
                        (d.axis_count, d.button_count, d.hat_count)
                        == (controller.axis_count, controller.button_count, controller.hat_count)
                        or (controller.is_gamepad and not controller.instance_token and d.name == controller.name)
                    )
                ]
                candidates_by_index[index] = verified or candidates
                previous = self._device_map.get(index)
                if previous is not None and previous.data.get("maestro_key") == controller.key:
                    matches = [
                        d
                        for d in candidates_by_index[index]
                        if d.device_guid == previous.device_guid and d.device_guid not in claimed_guids
                    ]
                    if len(matches) == 1:
                        mapped[index] = matches[0]
                        claimed_guids.add(matches[0].device_guid)
            # Reserve all known identities before matching new controllers by name.
            for index, controller in self._controller_map.items():
                if index in mapped:
                    continue
                if identity_groups.get(controller.key) and controller.native_guids:
                    matches = [d for d in candidates_by_index[index] if d.device_guid not in claimed_guids]
                    matches.sort(key=lambda d: native_priority(d, controller))
                    if matches:
                        mapped[index] = matches[0]
                        claimed_guids.add(matches[0].device_guid)
                    continue
                matches = [
                    d
                    for d in candidates_by_index[index]
                    if d.name == controller.name and d.device_guid not in claimed_guids
                ]
                if len(matches) == 1:
                    mapped[index] = matches[0]
                    claimed_guids.add(matches[0].device_guid)
            self._device_map = mapped
            # Unselected local gamepads are still real input devices. Publish
            # their single native identity without assigning an output slot.
            attached_keys = {c.key for c in self._controller_map.values()}
            previous_inputs = {d.data["maestro_key"]: d.device_guid for d in self._native_gamepad_inputs}
            self._native_gamepad_inputs = []
            for key, owner in owners.items():
                if key in attached_keys:
                    continue
                group = [d for d in identity_groups[key] if d.device_guid not in ambiguous_guids]
                group.sort(key=lambda d: (d.device_guid != previous_inputs.get(key), *native_priority(d, owner)))
                if not group:
                    continue
                native = group[0]
                native.data.pop("maestro_output_summary", None)
                native.data.update(
                    maestro_key=key, maestro_native_guids=tuple(d.device_guid for d in group), maestro_native_input=True
                )
                native.name = owner.name
                native.device_type = gremlin.types.DeviceType.Maestro
                native.setVirtual(True)
                native.setGamepad(True)
                native.device_category = gremlin.types.DeviceCategory.Virtual
                native.virtual_id = native.vjoy_id = -1
                native.setAxisCallback(None)
                native.setButtonCallback(None)
                native.setHatCallback(None)
                self._native_gamepad_inputs.append(native)

    def syncBridge(self, *, snapshot=None) -> list[DeviceSummary]:
        """Load the bridge's active devices (JSON) into the controller map and publish them to the device list."""
        if not self.enabled:
            if snapshot is not None:
                from gremlin import joystick_handling

                known_devices = {
                    f"maestro://{self.client.host}:{self.client.port}/{row['id']}": dict(
                        row, active=any(device["id"] == row["id"] for device in snapshot["devices"])
                    )
                    for row in snapshot["definitions"]
                    if is_valid_gex_id(row["id"])
                }
                with self._lock:
                    self._controller_map.clear()
                    self._device_map.clear()
                    self._buffer_map.clear()
                    self._name_map.clear()
                    self._known_service_devices = known_devices
                    self._active_service_devices = {row["id"]: row for row in snapshot["devices"]}
                self.syncDinput()
                joystick_handling.set_maestro_devices(
                    self._native_gamepad_inputs, known_devices=known_devices,
                    inventory_devices=self._rail_inventory(known_devices),
                )
            return []
        self.LoadActiveControllers(snapshot=snapshot)
        self.populateDeviceList()
        with self._lock:
            return list(self._device_map.values())

    def controllerGuid(self, controller: MaestroController) -> dinput.GUID:
        """Generate a stable GUID for the given controller based on its ID and the host endpoint."""
        return dinput.GUID(uuid.uuid5(uuid.NAMESPACE_URL, controller.key))

    @staticmethod
    def _rail_inventory(known_devices):
        """Build display-only summaries for Bridge cab definitions."""
        devices = []
        for key, row in (known_devices or {}).items():
            if row.get("profileId") != RAIL_PROFILE_ID:
                continue
            device = dinput.DeviceSummary()
            device.device_guid = dinput.GUID(uuid.uuid5(uuid.NAMESPACE_URL, key))
            name = row.get("name") or RAIL_PROFILE_ID
            if name == row["id"] and name != RAIL_PROFILE_ID:
                name = f"{RAIL_PROFILE_ID} ({name})"
            device.name = name
            device.vendor_id, device.product_id = RAIL_VENDOR_ID, RAIL_PRODUCT_ID
            device.axis_count, device.button_count = len(RAIL_AXIS_LABELS), len(RAIL_BUTTON_LABELS)
            device.axis_id_map = {axis: axis for axis in range(1, device.axis_count + 1)}
            device.linear_id_map = dict(device.axis_id_map)
            device.axis_names = dict(enumerate(RAIL_AXIS_LABELS, 1))
            device.data.update(
                maestro_key=key, maestro_profile_id=RAIL_PROFILE_ID, maestro_inventory_only=True,
                axis_names=dict(device.axis_names), button_names=dict(enumerate(RAIL_BUTTON_LABELS, 1)),
                maestro_viewer_axes=(0.0,) * device.axis_count, maestro_viewer_buttons=frozenset(),
            )
            device.setAxisCallback(lambda axis, d=device: round(d.data["maestro_viewer_axes"][axis - 1] * 32767))
            device.setButtonCallback(lambda button, d=device: button in d.data["maestro_viewer_buttons"])
            device.device_type = gremlin.types.DeviceType.Maestro
            device.setVirtual(True)
            device.device_category = gremlin.types.DeviceCategory.Virtual
            device.input_enabled = False
            device.setConnected(bool(row["active"]))
            devices.append(device)
        return devices

    @contextmanager
    def _rail_read_client(self):
        client = self.client
        if client is not None:
            yield client
            return

        config = gremlin.config.Configuration()
        client = MaestroOscClient(
            config.maestro_osc_host, config.maestro_osc_port,
            config.maestro_osc_reply_host, config.maestro_osc_reply_port,
            timeout=0.25, attempts=1,
        )
        try:
            yield client
        finally:
            client.close()

    def readRailInventory(self):
        """Read cab definitions without connecting Maestro output."""
        try:
            with self._rail_read_client() as client:
                definitions = [row for row in client.list("/maestro_definitions") if row.get("profileId") == RAIL_PROFILE_ID]
                if not definitions:
                    return []
                active = {row["id"] for row in client.list("/maestro_devices")}
                endpoint = f"maestro://{client.host}:{client.port}"
                return self._rail_inventory({
                    f"{endpoint}/{row['id']}": dict(row, active=row["id"] in active) for row in definitions
                })
        except (OSError, RuntimeError, ValueError):
            return []

    def readRailViewerStates(self, keys):
        """Sample Bridge state without attaching or writing to a cab."""
        samples = {}
        try:
            with self._rail_read_client() as client:
                endpoint = f"maestro://{client.host}:{client.port}/"
                for key in keys:
                    if not key.startswith(endpoint):
                        continue
                    try:
                        device_id = key.removeprefix(endpoint)
                        _, reply_id, payload = client._request("/maestro_state", device_id, timeout=0.25, attempts=1)
                        if reply_id != device_id:
                            continue
                        state = json.loads(payload)
                        axes = tuple(max(-1.0, min(1.0, 2 * state["axes"][axis] - 1)) for axis in RAIL_AXIS_SELECTORS)
                        buttons = frozenset(state["pressedButtons"])
                    except (MaestroServiceError, OSError, KeyError, ValueError, TypeError):
                        continue
                    samples[key] = axes, buttons
        except (OSError, RuntimeError, ValueError):
            pass
        return samples

    def populateDeviceList(self, *, inputs_scanned=False):
        """Publish selected service devices to Gremlin's virtual device registry.

        Use native DirectInput identities where they can be matched uniquely.
        Unmatched devices use stable endpoint/device identities. Rail exposes
        its controls as joystick inputs driven by Gremlin's output writes.
        """
        from gremlin import joystick_handling
        from gremlin.types import DeviceCategory, DeviceType

        if not inputs_scanned:
            self.syncDinput()
        devices = []
        with self._lock:
            for index, controller in self._controller_map.items():
                device = self._device_map.get(index)
                if device is None:
                    # build a new device summary for this controller since no match was found
                    device = dinput.DeviceSummary()
                    _host, _port = self.client.destination
                    # use a GUID that is unique to this device
                    device.device_guid = self.controllerGuid(controller)
                    # DeviceSummary.device_id stores a Gremlin GUID, not controller.service_device_id.
                    device.device_id = gremlin.util.normalize_guid(device.device_guid)
                    device.axis_count = controller.axis_count
                    device.button_count = controller.button_count
                    device.hat_count = controller.hat_count
                    device.vendor_id = controller.profile.VendorId
                    device.product_id = controller.profile.ProductId
                    for axis, name in enumerate(controller.axis_names[: controller.axis_count], 1):
                        device.linear_id_map[axis] = axis
                        device.axis_id_map[axis] = axis
                        device.axis_names[axis] = name
                    device.setConnected(True)
                    device.input_enabled = False
                if controller.is_gamepad and device.input_enabled:
                    # Native DirectInput layouts can combine triggers and expose
                    # fewer buttons than the bridge's addressable output state.
                    device.setAxisCallback(None)
                    device.setButtonCallback(None)
                    device.setHatCallback(None)
                else:
                    axis_map = dict(device.axis_id_map)
                    device.setAxisCallback(
                        lambda axis, i=index, mapping=axis_map: self._read_axis_raw(i, mapping.get(axis, axis))
                    )
                    device.setButtonCallback(lambda button, i=index: self._read_button(i, button))
                    device.setHatCallback(lambda hat, i=index: self._read_hat(i, hat))
                device.name = controller.name
                device.data.pop("maestro_output_summary", None)
                device.data["maestro_key"] = controller.key
                if controller.profile_id == RAIL_PROFILE_ID:
                    device.input_enabled = True
                    device.data["maestro_profile_id"] = controller.profile_id
                    device.data["maestro_input_from_output"] = True
                    device.axis_names.update(enumerate(RAIL_AXIS_LABELS[:controller.axis_count], 1))
                    device.data["axis_names"] = dict(device.axis_names)
                    device.data["button_names"] = dict(enumerate(RAIL_BUTTON_LABELS[:controller.button_count], 1))
                device.data["maestro_local_service"] = self._local_service
                device.device_type = DeviceType.Maestro
                device.device_category = DeviceCategory.Virtual
                device.setVirtual(True)
                device.setGamepad(controller.is_gamepad)
                device.virtual_id = index
                device.data["maestro_instance_token"] = controller.instance_token
                device.data["maestro_native_guids"] = controller.native_guids
                device.data["maestro_hid_path"] = controller.hid_path
                device.data["maestro_hid_index"] = controller.hid_index
                device.data["maestro_windows_order"] = controller.windows_order
                device.data["maestro_hid_order_valid"] = controller.hid_order_valid
                device.set_vjoy_id(joystick_handling._maestro_failover_id(device) or -1)
                if controller.is_gamepad and device.input_enabled:
                    device.data["maestro_native_input"] = True
                    # DirectInput's combined triggers/button layout is an input
                    # view. Output selectors still need the full bridge layout.
                    import copy

                    output = copy.copy(device)
                    output.data = dict(device.data)
                    output.data.pop("maestro_native_input", None)
                    output.input_enabled = False
                    # Native input and bridge output are views of one device;
                    # the GUID discovered by DirectInput is authoritative.
                    output.device_guid = device.device_guid
                    output.axis_count, output.button_count, output.hat_count = (
                        controller.axis_count,
                        controller.button_count,
                        controller.hat_count,
                    )
                    output.axis_id_map = {axis: axis for axis in range(1, controller.axis_count + 1)}
                    output.linear_id_map = dict(output.axis_id_map)
                    output.axis_names = dict(enumerate(controller.axis_names, 1))
                    output.setAxisCallback(lambda axis, i=index: self._read_axis_raw(i, axis))
                    output.setButtonCallback(lambda button, i=index: self._read_button(i, button))
                    output.setHatCallback(lambda hat, i=index: self._read_hat(i, hat))
                    device.data["maestro_output_summary"] = output
                devices.append(device)
                self._device_map[index] = device
            inventory_devices = self._rail_inventory(self._known_service_devices)
        published = joystick_handling.set_maestro_devices(
            devices + self._native_gamepad_inputs, known_devices=self._known_service_devices,
            inventory_devices=inventory_devices,
        )
        if isinstance(published, dict):
            by_key = {device.data.get("maestro_key"): device for device in published.values()}
            with self._lock:
                if not self._stopping.is_set():
                    for index, device in tuple(self._device_map.items()):
                        canonical = by_key.get(device.data.get("maestro_key"))
                        if canonical is not None and canonical.device_guid != device.device_guid:
                            self._device_map[index] = canonical

    def getDeviceAt(self, index: int) -> DeviceSummary:
        """Return the device at the given index, if it exists."""
        with self._lock:
            controller = self._controller_map.get(index)
            if controller is None:
                return None
            if index not in self._device_map:
                self.populateDeviceList()
            return self._device_map.get(index)

    def getMaestroControllerAt(self, index: int) -> MaestroController:
        """Return the maestro controller at the given index, if it exists."""
        return self._controller_map.get(index)

    def hasDeviceAt(self, index: int) -> bool:
        """Check if a device exists at the given index."""
        with self._lock:
            return index in self._controller_map

    def hasDevice(self, name: str) -> bool:
        with self._lock:
            return any(device.name == name for device in self._device_map.values())

    def _read_axis_raw(self, index, axis):
        """Return the retained OSC output in DirectInput's signed axis units."""
        with self._lock:
            controller = self._controller_map.get(index)
            if controller is None or not 1 <= axis <= controller.axis_count:
                return 0
            offset = (controller.button_count + 7) // 8 + (axis - 1) * 2
            return struct.unpack_from("<h", self._buffer_map[index], offset)[0]

    def _read_button(self, index, button):
        with self._lock:
            controller = self._controller_map.get(index)
            if controller is None or not 1 <= button <= controller.button_count:
                return False
            return bool(self._buffer_map[index][(button - 1) // 8] & (1 << ((button - 1) % 8)))

    def _read_hat(self, index, hat):
        with self._lock:
            controller = self._controller_map.get(index)
            if controller is None or not 1 <= hat <= controller.hat_count:
                return -1
            offset = (controller.button_count + 7) // 8 + controller.axis_count * 2 + hat - 1
            value = self._buffer_map[index][offset]
            return -1 if value == 255 else value * 4500

    def getController(self, key: int):
        return self._controller_map.get(key)

    def getAllDevices(self) -> list[DeviceSummary]:
        """Return JSON records for all active devices owned by the service."""
        self.client.list("/maestro_devices") if self.enabled else []
        controllers = []
        device_list = []
        for controller in controllers:
            device = self._device_map.get(controller.key)
            if device is not None:
                device_list.append(device)
        return device_list

    def addMissingControllers(self):
        if self.enabled:
            if gremlin.config.Configuration().maestro_device_map is not None:
                self.LoadActiveControllers()
                self.populateDeviceList()
                return
            count = min(GEX_MAX_DEVICES, max(0, gremlin.config.Configuration().maestro_device_count))
            for index in range(count):
                if index not in self._controller_map:
                    self.createJoystickController(at_index=index)

    def removeController(self, controller):
        """Deactivate one GEX controller, retaining its saved definition."""
        if not self.enabled or self._controller_map.get(controller.index) is not controller:
            return
        self.client.request("/maestro_remove", controller.id).raise_for_error()
        with self._lock:
            self._controller_map.pop(controller.index, None)
            self._device_map.pop(controller.index, None)
            self._buffer_map.pop(controller.index, None)
            self._dirty = True
        self.refreshDevices(reload=False)

    def removeAllControllers(self):
        """Deactivate only attached GEX devices; never remove other clients' devices."""
        for controller in list(self._controller_map.values()):
            self.removeController(controller)

    def _register_controller(self, controller):
        """Persist the id->slot mapping so LoadActiveControllers keeps devices whose ids are not GEX-N."""
        config = gremlin.config.Configuration()
        if config.maestro_device_map is not None and config.maestro_device_map.get(controller.id) != controller.index:
            config.maestro_device_map = {**config.maestro_device_map, controller.id: controller.index}
            config.save()

    def createJoystickController(
        self,
        name: str | None = None,
        axis_count=8,
        button_count=128,
        hat_count=4,
        definition: str | None = None,
        at_index=None,
        *,
        refresh=True,
    ) -> None | MaestroController:
        """Create a service-owned custom joystick controller.

        :param name: The name of the joystick controller, or None for the next free gex-N name.
        :param axis_count: The number of axes (0..8) - if definition is used this will be overwritten.
        :param button_count: The number of buttons (0..128) - if definition is used this will be overwritten.
        :param hat_count: The number of hats (0..4) - if definition is used this will be overwritten.
        :param definition: The definition string for the joystick controller (optional) - if set, defines the controller layout and overrides axis_count, button_count, and hat_count.
        :param at_index: The index at which to create the controller, use None or -1 to auto-assign.
        :return: The created MaestroController instance or None if creation failed.
        """
        if not self.ensureConnected():
            return None
        counts = ((axis_count, 8), (button_count, 128), (hat_count, 4))
        if any(type(n) is not int or not 0 <= n <= maximum for n, maximum in counts) or not any(n for n, _ in counts):
            raise ValueError("Maestro joystick requires 0..8 axes, 0..128 buttons, 0..4 hats and at least one control")
        index = None if at_index == -1 else at_index
        if index is None:
            index = next((i for i in range(GEX_MAX_DEVICES) if i not in self._controller_map), GEX_MAX_DEVICES)
        if type(index) is not int or not 0 <= index < GEX_MAX_DEVICES:
            syslog.warning(f"MAESTRO: controller index must be 0..{GEX_MAX_DEVICES - 1}")
            return None
        listener = gremlin.event_handler.EventListener()
        listener.pushDeviceChangeSuppression()
        try:
            name = name or self._next_controller_id()
            if not is_valid_gex_id(name):
                raise ValueError(f"GEX device id {name} must be 1-based")
            index = self._controller_slot(name, index)
            vendor_id = GEX_VENDOR_ID
            product_id = gex_product_id(name)
            # will throw an error if creation fails
            result = self.client.request(
                "/maestro_create_custom", name, name, button_count, axis_count, hat_count, vendor_id, product_id, True
            ).raise_for_error()  # @IgnoreException
            controller = self._cache_controller(
                result.data, {"kind": "custom", "axes": axis_count, "buttons": button_count, "hats": hat_count}, index
            )
            self._register_controller(controller)
            if refresh:
                self.refreshDevices(reload=False)
            return controller
        except (OSError, RuntimeError, ValueError) as error:
            syslog.error(f"MAESTRO: failed to create controller {index}: {error}")
            return None
        finally:
            listener.popDeviceChangeSuppression()

    def ensureControllerValid(self, definitions=None, devices=None) -> int:
        """ensures there are no duplicate GEX names on the host - keeps existing unique device_guid intact"""
        if not self.initialized or self.client is None:
            return 0
        refresh = definitions is None and devices is None
        try:
            if definitions is None:
                definitions = {row["id"]: row for row in self.client.list("/maestro_definitions")}
            if devices is None:
                devices = {row["id"]: row for row in self.client.list("/maestro_devices")}
        except (OSError, RuntimeError, ValueError) as error:
            syslog.error(f"MAESTRO: unable to check controller names: {error}")
            return 0

        def host_order(row):
            index = row.get("transportIndex")
            return index if type(index) is int and index >= 0 else float("inf")

        ordered = {row["id"]: row for row in sorted(devices.values(), key=host_order)}
        for device_id, row in definitions.items():
            ordered.setdefault(device_id, row)

        name_counts = {}
        groups = ([], [])  # Joysticks and gamepads have independent sequences.
        for device_id, row in ordered.items():
            name = row["name"].casefold()
            name_counts[name] = name_counts.get(name, 0) + 1
            if self._service_index(device_id) is not None:
                groups[device_id.startswith("gex-gp-")].append(row)
        affected = [group for group in groups if any(name_counts[row["name"].casefold()] > 1 for row in group)]
        repair_ids = {row["id"] for group in affected for row in group}
        used_names = {row["name"].casefold() for device_id, row in ordered.items() if device_id not in repair_ids}
        renames = []
        for group in affected:
            make_id = self._gamepad_id if group[0]["id"].startswith("gex-gp-") else self._joystick_id
            available = [
                make_id(index) for index in range(GEX_MAX_DEVICES) if make_id(index).casefold() not in used_names
            ]
            if len(available) < len(group):
                syslog.error("MAESTRO: not enough free GEX names to repair duplicate controller names")
                return 0
            for row, name in zip(group, available):
                used_names.add(name.casefold())
                if row["name"] != name:
                    renames.append((row["id"], name))

        renamed = 0
        for device_id, name in renames:
            try:
                result = self.client.request("/maestro_rename", device_id, name)
                if not result:
                    syslog.error(f"MAESTRO: failed to rename {device_id}: {result.code}: {result.message}")
                    continue
            except (OSError, RuntimeError, ValueError) as error:
                syslog.error(f"MAESTRO: failed to rename {device_id}: {error}")
                continue
            for snapshot in (definitions, devices):
                if device_id in snapshot:
                    snapshot[device_id]["name"] = name
            renamed += 1
            syslog.info(f"MAESTRO: renamed {device_id} to {name}")
        if renamed and refresh:
            self.refreshDevices()
        return renamed

    def createGamepadController(
        self, name: str | None = None, definition: str | None = None, at_index=None, *, refresh=True
    ) -> None | MaestroController:
        """Create a service-owned Xbox 360 gamepad controller.

        :param name: The name of the gamepad controller, or None for the next free gex-gp-N name.
        :param definition: The definition string for the gamepad controller (see list above in comment header)
        :param at_index: The index at which to create the controller, use None or -1 to auto-assign.

        There is a max of MAX_GAMEPADS gamepad controllers supported by XINPUT (players 1 to 4).


        """
        if not self.ensureConnected():
            return None
        index = None if at_index == -1 else at_index

        # get number of currently assigned gamepad controllers
        assigned_gamepads = self.getGamepadCount()
        if assigned_gamepads >= MAX_GAMEPADS:
            syslog.warning(
                f"MAESTRO: createGamepadController() failed: The maximum number of gamepad controllers ({MAX_GAMEPADS}) has been reached."
            )
            return None

        # grab the next available device index
        if index is None:
            index = next((i for i in range(GEX_MAX_DEVICES) if i not in self._controller_map), GEX_MAX_DEVICES)
        if type(index) is not int or not 0 <= index < GEX_MAX_DEVICES:
            syslog.warning(f"MAESTRO: controller index must be 0..{GEX_MAX_DEVICES - 1}")
            return None
        listener = gremlin.event_handler.EventListener()
        listener.pushDeviceChangeSuppression()
        try:
            name = name or self._next_controller_id(gamepad=True)
            if not is_valid_gex_id(name):
                raise ValueError(f"GEX device id {name} must be 1-based")
            index = self._controller_slot(name, index)
            result = self.client.request("/maestro_create_gamepad", name, name, True).raise_for_error()
            controller = self._cache_controller(result.data, {"kind": "gamepad"}, index)
            self._register_controller(controller)
            if refresh:
                self.refreshDevices(reload=False)
            return controller
        except (OSError, RuntimeError, ValueError) as error:
            syslog.error(f"MAESTRO: failed to create gamepad controller {index}: {error}")
            return None
        finally:
            listener.popDeviceChangeSuppression()

    def refreshDevices(self, reload=True):
        """Refresh the device list from maestro after a device was added or removed."""
        if not self.enabled:
            return
        try:
            if reload:
                self.LoadActiveControllers()
            self.populateDeviceList()
            self.sync(force=True, inputs_scanned=True)
        except Exception:
            syslog.exception("MAESTRO: device list refresh failed")

    def deleteDevice(self, service_device_id: str, *, refresh=True) -> MaestroResult:
        """Delete by the service's unique device ID, then publish the remaining targets."""
        result = self.client.request("/maestro_delete", service_device_id)
        if not result and result.code != "identity_retained":
            syslog.error(
                f"MAESTRO: failed to delete service device {service_device_id}: {result.code}: {result.message}"
            )
        else:
            # An intentional deletion must not trigger another default-device offer.
            self._default_devices_prompted = True
            if refresh:
                self.refreshDevices()
        return result

    def deleteAll(self) -> MaestroResult:
        """Explicit host-wide cleanup, including inactive and unlisted controllers."""
        result = self.client.request("/maestro_delete_all", timeout=120, attempts=1)
        if result or result.code == "identity_retained":
            self._default_devices_prompted = True
            self.refreshDevices()
        return result

    def pidToIndex(self, pid: int) -> int:
        """Convert the legacy logical PID API; hardware PIDs identify service devices."""
        index = pid - GEX_PID_BASE
        return index if 0 <= index < 16 else -1

    def getDevice(self, pid: int):
        """Look up DirectInput using a legacy GEX logical PID (base + index)."""
        if self._dirty:
            self.syncDinput()
        return self._device_map.get(self.pidToIndex(pid))

    @staticmethod
    def _neutral_buffer(controller):
        size = (controller.button_count + 7) // 8 + controller.axis_count * 2
        return bytearray(size) + bytearray([255] * controller.hat_count)

    def getBuffer(self, device_index):
        """Return the local service-layout snapshot; mutating it sends no OSC."""
        return self._buffer_map.get(device_index)

    def _control(self, device_index, control_index, kind):
        controller = self._controller_map.get(device_index)
        if controller is None:
            return None
        count = getattr(controller, f"{kind}_count")
        if type(control_index) is not int or not 1 <= control_index <= count:
            raise ValueError(f"Maestro {kind} index must be 1..{count}")
        return controller

    def _notify_output(self, device_index, input_type, input_id, value, *, input_value=None):
        """Publish retained output state and mirror Rail control changes into input."""
        import gremlin.event_handler
        from gremlin import joystick_handling
        from gremlin.types import EventSourceType

        with self._lock:
            controller = self._controller_map.get(device_index)
            if controller is None:
                return
            # syncDinput replaces the temporary native match map, including
            # clearing it for remote bridges or unmatched local HID devices.
            # UI listeners use the identity published in the device registry.
            device = next(
                (
                    device
                    for device in joystick_handling.maestro_devices()
                    if device.virtual_id == device_index and device.data.get("maestro_key") == controller.key
                ),
                None,
            )
            if device is None:
                return
            if input_type == InputType.JoystickAxis:
                input_id = device.axis_sequence_to_input_id(input_id - 1)
            device_guid = device.device_guid
        event = gremlin.event_handler.Event(
            device_guid=device_guid,
            event_type=input_type,
            identifier=input_id,
            value=value,
            is_axis=input_type == InputType.JoystickAxis,
            is_pressed=bool(value) if input_type == InputType.JoystickButton else None,
            source=EventSourceType.Virtual,
        )
        el = gremlin.event_handler.EventListener()
        el.vjoy_output_event.emit(event)
        el.vjoy_output_event_ui.emit(event)
        if input_value is not None and device.data.get("maestro_input_from_output"):
            native_type = dinput.InputType.Axis if event.is_axis else dinput.InputType.Button
            el.process_joystick_input(dinput.InputEvent.from_values(device_guid, native_type, input_id, input_value))

    def _set_axis(self, device_index, axis_index, value):
        controller = self._control(device_index, axis_index, "axis")
        if controller is None:
            return
        if not math.isfinite(value):
            raise ValueError("Maestro axis value must be finite")
        value = max(-1.0, min(1.0, value))
        raw = value * 32767
        raw = math.floor(raw + 0.5) if raw >= 0 else math.ceil(raw - 0.5)
        offset = (controller.button_count + 7) // 8 + (axis_index - 1) * 2
        buffer = self._buffer_map[device_index]
        previous, = struct.unpack_from("<h", buffer, offset)
        struct.pack_into("<h", buffer, offset, raw)
        return raw if raw != previous else None

    def setAxis(self, device_index: int, axis_index: int, value: float):
        """Write a one-based axis, converting GEX -1..1 to service 0..1."""
        with output_lock, self._lock:
            if not self.enabled or self._stopping.is_set():
                return
            controller = self._control(device_index, axis_index, "axis")
            if controller is None:
                return
            if not math.isfinite(value):
                raise ValueError("Maestro axis value must be finite")
            value = max(-1.0, min(1.0, value))
            self.client.write(f"/maestro_axis/{controller.id}/{controller.axis_names[axis_index - 1]}", (value + 1) / 2)
            raw = self._set_axis(device_index, axis_index, value)
            controller.last_axis_outputs[axis_index] = (value,)
        self._notify_output(device_index, InputType.JoystickAxis, axis_index, value, input_value=raw)

    def _set_button(self, device_index, button_index, is_pressed):
        if self._control(device_index, button_index, "button") is None:
            return
        offset, bit = divmod(button_index - 1, 8)
        buffer = self._buffer_map[device_index]
        previous = bool(buffer[offset] & (1 << bit))
        if is_pressed:
            buffer[offset] |= 1 << bit
        else:
            buffer[offset] &= ~(1 << bit)
        return int(bool(is_pressed)) if bool(is_pressed) != previous else None

    def setButton(self, device_index: int, button_index: int, is_pressed: bool):
        """Write a one-based descriptor button, including buttons 33..128."""
        with self._lock:
            if not self.enabled or self._stopping.is_set():
                return
            controller = self._control(device_index, button_index, "button")
            if controller is None:
                return
            self.client.write(f"/maestro_button/{controller.id}/{button_index}", int(bool(is_pressed)))
            input_value = self._set_button(device_index, button_index, is_pressed)
        self._notify_output(device_index, InputType.JoystickButton, button_index, bool(is_pressed), input_value=input_value)

    def _set_hat(self, device_index, hat_index, value):
        controller = self._control(device_index, hat_index, "hat")
        if controller is None:
            return
        offset = (controller.button_count + 7) // 8 + controller.axis_count * 2 + hat_index - 1
        self._buffer_map[device_index][offset] = value - 1 if value else 255

    def setHat(self, device_index: int, hat_index: int, position: tuple):
        """Write a one-based independent hat using a GEX (x, y) direction."""
        with self._lock:
            if not self.enabled or self._stopping.is_set():
                return
            controller = self._control(device_index, hat_index, "hat")
            if controller is None:
                return
            value = HAT_POSITIONS.get(position, 0)
            self.client.write(f"/maestro_hat/{controller.id}/{hat_index}", value)
            self._set_hat(device_index, hat_index, value)
        direction = next(direction for direction, code in HAT_POSITIONS.items() if code == value)
        self._notify_output(device_index, InputType.JoystickHat, hat_index, direction)

    def syncBuffer(self, device_index: int):
        """Refresh the local snapshot from DirectInput without sending outputs."""
        import gremlin.joystick_handling

        with self._lock:
            device = self._device_map.get(device_index)
            controller = self._controller_map.get(device_index)
            if device is None or controller is None:
                return
            for axis in range(1, controller.axis_count + 1):
                input_id = device.axis_sequence_to_input_id(axis - 1)
                self._set_axis(device_index, axis, gremlin.joystick_handling.get_axis(device.device_guid, input_id))
            for button in range(1, controller.button_count + 1):
                self._set_button(device_index, button, gremlin.joystick_handling.get_button(device.device_guid, button))
            for hat in range(1, controller.hat_count + 1):
                position = gremlin.joystick_handling.get_hat_position(device.device_guid, hat)
                self._set_hat(device_index, hat, HAT_POSITIONS.get(position, 0))

    def removeDevice(self):
        """Legacy single-controller removal hook."""
        controller = getattr(self, "controller", None)
        if controller is not None:
            self.removeController(controller)
            self.controller = None


class MaestroAxis:
    def __init__(self, device, index):
        self.device, self.axis_id = device, index

    @property
    def value(self):
        return self.device.maestro._read_axis_raw(self.device.id, self.axis_id) / 32767

    @property
    def last_output(self):
        return self.device.controller.last_axis_outputs.get(self.axis_id)

    @value.setter
    def value(self, value):
        self.device.maestro.setAxis(self.device.id, self.axis_id, value)

    def set_absolute_value(self, value):
        self.value = value


class MaestroButton:
    def __init__(self, device, index):
        self.device, self.button_id = device, index

    @property
    def is_pressed(self):
        return self.device.maestro._read_button(self.device.id, self.button_id)

    @is_pressed.setter
    def is_pressed(self, value):
        self.device.maestro.setButton(self.device.id, self.button_id, value)


class MaestroHat:
    def __init__(self, device, index):
        self.device, self.hat_id = device, index

    @property
    def direction(self):
        degrees = self.device.maestro._read_hat(self.device.id, self.hat_id)
        value = 0 if degrees == -1 else degrees // 4500 + 1
        return next(position for position, code in HAT_POSITIONS.items() if code == value)

    @direction.setter
    def direction(self, value):
        self.device.maestro.setHat(self.device.id, self.hat_id, value)


class MaestroOutputDevice:
    """vjoy.VJoy-compatible axis/button/hat access backed by Maestro OSC."""

    def __init__(self, index, maestro=None):
        self.id = index
        self.maestro = maestro if maestro is not None else Maestro()
        self.maestro.markOutputUsed()

    @property
    def controller(self):
        controller = self.maestro.getController(self.id)
        if controller is None:
            raise RuntimeError(f"Maestro device {self.id} is unavailable")
        return controller

    @property
    def axis_count(self):
        return self.controller.axis_count

    @property
    def button_count(self):
        return self.controller.button_count

    @property
    def hat_count(self):
        return self.controller.hat_count

    def is_axis_valid(self, axis_id=None, linear_index=None):
        index = axis_id if axis_id is not None else linear_index
        return type(index) is int and 1 <= index <= self.axis_count

    def is_button_valid(self, index):
        return type(index) is int and 1 <= index <= self.button_count

    def is_hat_valid(self, index):
        return type(index) is int and 1 <= index <= self.hat_count

    def axis(self, axis_id=None, linear_index=None):
        index = axis_id if axis_id is not None else linear_index
        if not self.is_axis_valid(index):
            raise ValueError(f"Invalid Maestro axis: {index}")
        return MaestroAxis(self, index)

    def button(self, index):
        if not self.is_button_valid(index):
            raise ValueError(f"Invalid Maestro button: {index}")
        return MaestroButton(self, index)

    def hat(self, index):
        if not self.is_hat_valid(index):
            raise ValueError(f"Invalid Maestro hat: {index}")
        return MaestroHat(self, index)


class _MaestroDialogSignals(QtCore.QObject):
    completed = QtCore.Signal(object, object)


@dataclass(frozen=True)
class MaestroProfileInfo:
    """Capabilities returned for a specific service device.

    ``service_device_id`` is the requested device's unique ID on the bridge.
    ``id`` copies the capabilities payload's "id": catalog devices return a
    shared profile ID here, while custom joysticks can return a service device ID.
    ``profile_id`` copies an explicit "profileId" if supplied by the bridge.
    ``name`` is a display name. Only service_device_id identifies a delete target.

    Example: service devices "gex-1" and "external-stick" can both have
    id="shared-layout" and name="Shared joystick" without being the same device.
    """

    id: str = ""  # Capabilities payload ID; may be a profile shared by multiple devices
    name: str = ""  # Display name; may be shared by unrelated devices
    type: str = ""  # Maestro device type - e.g., "joystick", "wheel", etc. or "custom" for custom joystick device
    vendor_id: int = 0  # USB vendor ID
    product_id: int = 0  # USB product ID
    deployable: bool = False  # Whether the device is deployable in Maestro
    axis_names: tuple = ()  # Names of the axes
    button_count: int = 0  # physical buttons (ButtonCount)
    addressable_buttons: int = 0  # Number of addressable buttons
    hat_count: int = 0  # Number of hats
    has_hat: bool = False  # Whether the device has a hat
    hat_logical_min: int | None = None  # Logical minimum value for the hat
    hat_logical_max: int | None = None  # Logical maximum value for the hat
    button_map: tuple | None = None  # Mapping of buttons
    kind: str = "profile"  # Kind of the profile
    used_profile_name: str | None = (
        None  # Name of the used profile to build the device in Maestro (if one was used from an emulation)
    )
    profile_id: str = ""  # Optional "profileId" from the capabilities payload
    service_device_id: str = ""  # Unique ID on the bridge, supplied by the request caller

    @property
    def device_id(self) -> str:
        """Compatibility alias for service_device_id; unrelated to DeviceSummary.device_id."""
        return self.service_device_id

    @property
    def axis_count(self) -> int:
        return len(self.axis_names)

    @classmethod
    def from_dict(cls, data: dict, service_device_id: str = ""):
        """Decode capabilities; the caller supplies the service ID used for the request."""
        button_count = data.get("buttonCount") or 0
        button_map = data.get("buttonMap")
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            type=data.get("type", ""),
            vendor_id=data.get("vendorId", 0),
            product_id=data.get("productId", 0),
            deployable=data.get("deployable", False),
            axis_names=tuple(data.get("axes") or ()),
            button_count=button_count,
            addressable_buttons=data.get("addressableButtons") or button_count,
            hat_count=data.get("hatCount") or 0,
            has_hat=data.get("hasHat", False),
            hat_logical_min=data.get("hatLogicalMin"),
            hat_logical_max=data.get("hatLogicalMax"),
            button_map=tuple(button_map) if button_map is not None else None,
            kind=data.get("kind") or "profile",
            used_profile_name=data.get("usedProfileName"),
            profile_id=data.get("profileId", ""),
            service_device_id=service_device_id,
        )


class MaestroProfileDevicesDialog(QRememberDialog):
    """Confirm the devices needed to load a profile."""

    def __init__(self, device_names: tuple[str, ...], parent=None):
        super().__init__("MaestroProfileDevicesDialog", width=480, height=240, parent=parent)
        self.setWindowTitle("Missing Maestro devices")
        self.setModal(True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_QuitOnClose, False)

        layout = QtWidgets.QVBoxLayout(self)
        count = len(device_names)
        noun = "device" if count == 1 else "devices"
        description = QDataLabel(
            f"This profile needs {count} additional Maestro {noun}. GEX will reuse any saved definitions."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        names = QDataLabel("\n".join(device_names))
        names.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        names.setWordWrap(True)
        layout.addWidget(QScrollableWidget(names, horizontal_scroll=False))

        self.create_button = QDataPushButton("Create devices", clicked=self.accept)
        self.create_button.setAutoDefault(False)
        self.cancel_button = QDataPushButton("Continue without devices", clicked=self.reject)
        self.cancel_button.setDefault(True)
        self.cancel_button.setFocus()
        layout.addWidget(getHContainer(["||", self.create_button, self.cancel_button], widget_only=True, auto_size=True))


class MaestroDefaultDevicesDialog(QRememberDialog):
    """Offer a bounded number of standard GEX joysticks before loading profiles."""

    def __init__(self, parent=None):
        super().__init__("MaestroDefaultDevicesDialog", width=480, height=230, parent=parent)
        self.setWindowTitle("Create default Maestro joysticks?")
        self.setModal(True)
        # Startup can show this dialog before the main window exists.
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_QuitOnClose, False)
        layout = QtWidgets.QVBoxLayout(self)
        description = QDataLabel(
            "No default Maestro joysticks (gex-1 to gex-4) were found. "
            "Create default joysticks before loading the profile?\n\n"
            "Each joystick has 8 axes, 128 buttons, and 4 hats."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        self.count_widget = QIntLineEdit(min_range=1, max_range=GEX_MAX_DEVICES, value=4, chars=3)
        layout.addWidget(
            getHContainer([f"Number of joysticks (1–{GEX_MAX_DEVICES}):", self.count_widget], widget_only=True)
        )
        self.warning_widget = QWarningWidget(autohide=True)
        layout.addWidget(self.warning_widget)
        layout.addStretch()
        self.create_button = QDataPushButton("Create devices", clicked=self._accept)
        self.cancel_button = QDataPushButton("Not now", clicked=self.reject)
        layout.addWidget(
            getHContainer(["||", self.create_button, self.cancel_button], widget_only=True, auto_size=True)
        )

    @property
    def device_count(self) -> int:
        return self.count_widget.value()

    def _accept(self):
        count = self.device_count
        if type(count) is not int or not 1 <= count <= GEX_MAX_DEVICES:
            self.warning_widget.setText(f"Choose between 1 and {GEX_MAX_DEVICES} joysticks.")
            return
        self.accept()


class MaestroNewDeviceDialog(QRememberDialog):
    """Collects all parameters needed to create a Maestro device: a custom joystick or a Maestro profile."""

    def __init__(self, profiles, existing_ids, parent=None):
        super().__init__("MaestroNewDeviceDialog", width=480, height=320, parent=parent)
        self.setWindowTitle("New Maestro Device")
        self.setModal(True)
        self._profiles = profiles
        self._existing_ids = set(existing_ids)

        self.profile_widget = QDataComboBox(wheel_enabled=False)
        self.profile_widget.addItem("Custom joystick", "")
        for profile in sorted(profiles.values(), key=lambda p: p["name"].casefold()):
            if profile.get("deployable") and profile["type"].lower() not in ("keyboard", "mouse"):
                self.profile_widget.addItem(profile["name"], profile["id"])
        self.axes_widget = QIntLineEdit(min_range=0, max_range=8, value=8, chars=3)
        self.buttons_widget = QIntLineEdit(min_range=0, max_range=128, value=128, chars=4)
        self.hats_widget = QIntLineEdit(min_range=0, max_range=4, value=4, chars=3)
        self.active_widget = QDataCheckbox("Active on host", checked=True)
        self.include_widget = QDataCheckbox("Include in Gremlin", checked=True)
        self.warning_widget = QWarningWidget(autohide=True)
        self.create_button = QDataPushButton("Create", clicked=self._accept)
        self.cancel_button = QDataPushButton("Cancel", clicked=self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        for widgets in (
            ["Profile:", self.profile_widget],
            ["Axes:", self.axes_widget, "Buttons:", self.buttons_widget, "Hats:", self.hats_widget],
            [self.active_widget, self.include_widget],
        ):
            layout.addWidget(getHContainer(widgets, widget_only=True))
        layout.addWidget(self.warning_widget)
        layout.addStretch()
        layout.addWidget(
            getHContainer(["||", self.create_button, self.cancel_button], widget_only=True, auto_size=True)
        )

        self.profile_widget.currentIndexChanged.connect(self._profile_changed)
        self._profile_changed()

    def _is_gamepad(self) -> bool:
        profile = self._profiles.get(self.profile_widget.currentData(), {})
        return profile.get("type", "").lower() == "gamepad"

    def _next_id(self) -> str:
        """Next free GEX-managed ID: gex-N for joysticks, gex-gp-N for gamepads."""
        prefix = "gex-gp-" if self._is_gamepad() else "gex-"
        for index in range(1, (MAX_GAMEPADS if self._is_gamepad() else GEX_MAX_DEVICES) + 1):
            if f"{prefix}{index}" not in self._existing_ids:
                return f"{prefix}{index}"
        return ""

    def _profile_changed(self, *args):
        profile_id = self.profile_widget.currentData()
        for widget in (self.axes_widget, self.buttons_widget, self.hats_widget):
            widget.setEnabled(not profile_id)
        if profile_id:
            profile = self._profiles.get(profile_id, {})
            self.axes_widget.setValue(len(profile.get("axes", [])))
            self.buttons_widget.setValue(min(profile.get("addressableButtons", 32), 128))
            self.hats_widget.setValue(profile.get("hatCount", 1))

    def _accept(self):
        custom = not self.profile_widget.currentData()
        if not self._next_id():
            self.warning_widget.setText(
                f"The maximum of {MAX_GAMEPADS if self._is_gamepad() else GEX_MAX_DEVICES} GEX devices of this type already exists."
            )
            return
        if (
            custom
            and (self.axes_widget.value() or 0) + (self.buttons_widget.value() or 0) + (self.hats_widget.value() or 0)
            == 0
        ):
            self.warning_widget.setText("A custom joystick requires at least one axis, button or hat.")
            return
        self.accept()

    @property
    def include(self) -> bool:
        return self.include_widget.isChecked()

    def definition(self) -> dict:
        """Encode a new service device; "id" is unique and "name" is only its initial label."""
        service_device_id = self._next_id()
        custom = not self.profile_widget.currentData()
        return {
            "id": service_device_id,
            "kind": "custom" if custom else "profile",
            "profileId": self.profile_widget.currentData() or "custom-" + service_device_id,
            "name": RAIL_PROFILE_ID if self.profile_widget.currentData() == RAIL_PROFILE_ID else service_device_id,
            "axes": self.axes_widget.value() if custom else 0,
            "buttons": self.buttons_widget.value() if custom else 0,
            "hats": self.hats_widget.value() if custom else 0,
            "enabled": self.active_widget.isChecked(),
        }


class MaestroDialog(QRememberDialog):
    """Manage one bridge endpoint using service_device_id as the row/selection key.

    Inventory "id" fields are service device IDs; profile "id" fields are layout
    IDs. Display names are presentation only. See the module's identifier glossary.
    """

    devices_changed = QtCore.Signal()

    GAMEPAD_LIGHT_COLOR = "#1CA7A7"
    GAMEPAD_DARK_COLOR = "#2F6E66"

    FAILOVER_GAMEPAD_LIGHT_COLOR = "#1C7BA7"
    FAILOVER_GAMEPAD_DARK_COLOR = "#36647E"

    FAILOVER_JOYSTICK_LIGHT_COLOR = "#1C64A7"
    FAILOVER_JOYSTICK_DARK_COLOR = "#2F6EA8"

    JOYSTICK_LIGHT_COLOR = "#1CA746"
    JOYSTICK_DARK_COLOR = "#2B6339"

    def __init__(self, parent=None):
        super().__init__("MaestroDialog", width=920, height=760, parent=parent)
        self.setWindowTitle("Maestro Devices")
        self.setModal(True)
        self.config = gremlin.config.Configuration()
        self.maestro = Maestro()
        self.maestro.connected_changed.connect(self._handle_maestro_connection_changed)
        self.verbose = self.config.verbose_mode_maestro

        self._busy = False
        self._tested_settings = None
        self._bridge_version = None
        self._definitions_by_service_id = {}  # service_device_id -> device/definition JSON
        self._profiles_by_profile_id = {}  # shared profile_id -> profile JSON
        self._selected_service_device_ids = set()  # device IDs, never names or profile IDs
        self._previous = None
        self._completion = None
        self._signals = _MaestroDialogSignals(self)
        self._signals.completed.connect(self._completed, QtCore.Qt.ConnectionType.QueuedConnection)
        layout = QtWidgets.QVBoxLayout(self)
        self._selection_widgets_by_service_id = {}  # service_device_id -> checkbox

        self.localhost_widget = QDataCheckbox(
            "LocalHost",
            tooltip="Use localhost for Maestro connection. Use this when the Maestro service is running on the same machine as GEX.",
            callback=self._handle_localhost_mode_changed,
            value=self.config.maestro_use_localhost,
        )

        self.connection_group = QGroupBoxV("Maestro Bridge service")
        self.bridge_version_widget = QtWidgets.QLabel()
        self.bridge_version_widget.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.host_widget = QDataLineEdit(
            self.config.maestro_osc_host, tooltip="Host name or IPv4 address of the Maestro service"
        )
        self.host_widget.textChanged.connect(self._handle_host_changed)
        self.port_widget = QIntLineEdit(
            min_range=1,
            max_range=65535,
            value=self.config.maestro_osc_port,
            chars=6,
            callback=self._handle_port_changed,
        )
        self.reply_host_widget = QDataIPLineEdit(self.config.maestro_osc_reply_host)
        self.reply_host_widget.textChanged.connect(self._handle_reply_host_changed)
        self.reply_port_widget = QIntLineEdit(
            min_range=1,
            max_range=65535,
            value=self.config.maestro_osc_reply_port,
            chars=6,
            callback=self._handle_reply_port_changed,
        )
        self.refresh_button = Buttons.getRefreshWidget(
            "Refresh Devices", callback=self._refresh_devices, tooltip="Refresh the list of connected Maestro devices"
        )
        self.reply_host_self_widget = QDataPushButton("Self", clicked=self._handle_set_self_reply_host)
        self.ping_button = QDataPushButton("Ping Maestro", clicked=self._handle_ping_maestro)
        self.discover_widget = QDataPushButton(
            "Scan", clicked=self._handle_discover_maestro, tooltip="Discover GEX Bridge Service host"
        )
        self.discover_widget.setIcon(Icons.scanIcon())
        self.select_none_button = QDataPushButton(
            "Select None", clicked=self._handle_select_none, tooltip="Deselect all devices"
        )
        self.select_all_button = QDataPushButton(
            "Select All", clicked=self._handle_select_all, tooltip="Select all devices"
        )
        self.delete_all_button = QDataPushButton(
            "Delete Selected",
            clicked=self._handle_delete_selected_devices,
            tooltip="Deletes selected devices",
        )
        self.clear_host_button = QDataPushButton(
            "Delete All", clicked=self._confirm_delete_all,
            tooltip="Delete every controller and saved definition on this bridge, including unchecked devices.",
        )

        self.host_container = getHContainer(
            [
                "Host:",
                self.host_widget,
            ],
            widget_only=True,
        )

        self.reply_host_container = getHContainer(
            ["Reply Host:", self.reply_host_widget, self.reply_host_self_widget],
            widget_only=True,
        )

        self.reply_container = getHContainer(
            [
                self.reply_host_container,
                "Reply Port:",
                self.reply_port_widget,
            ],
            widget_only=True,
        )

        self.connection_group.addWidget(
            getHContainer(
                [
                    self.localhost_widget,
                    self.host_container,
                    "Port:",
                    self.port_widget,
                    self.bridge_version_widget,
                    self.refresh_button,
                    # self.ping_button,
                    self.discover_widget,
                ],
                widget_only=True,
            )
        )

        self.connection_group.addWidget(self.reply_container)

        layout.addWidget(self.connection_group)
        self.status_widget = QDataLabel("Enter the service address and test the connection.")
        self.status_widget.setWordWrap(True)
        self.status_widget.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        layout.addWidget(self.status_widget)
        self.warning_widget = QWarningWidget(autohide=True)
        layout.addWidget(self.warning_widget)

        self.devices_group = QGroupBoxV("Devices on host — check devices to include in Gremlin")
        self.device_list = QScrollableWidget(stretch=False, horizontal_scroll=False)
        self.device_list.getLayout().setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        self.device_list.setMinimumHeight(150)
        self.devices_group.addWidget(self.device_list)
        self.new_button = QDataPushButton(
            "New Device", clicked=self._create_new_joystick, tooltip="Creates a new Maestro virtual device"
        )

        # presets
        presets = {
            "Create one Joystick 8/128/4": {
                "type": "joystick",
                "count": 1,
                "axes": 8,
                "buttons": 128,
                "hats": 4,
                "tooltip": "Create one joystick with the next free gex-N name, 128 buttons, 8 axes and 4 hats",
            },
            "Create four Joysticks 8/128/4": {
                "type": "joystick",
                "count": 4,
                "axes": 8,
                "buttons": 128,
                "hats": 4,
                "tooltip": "Create four sequentially named joysticks with 128 buttons, 8 axes and 4 hats",
            },
            "Create eight Joysticks 8/128/4": {
                "type": "joystick",
                "count": 8,
                "axes": 8,
                "buttons": 128,
                "hats": 4,
                "tooltip": "Create eight sequentially named joysticks with 128 buttons, 8 axes and 4 hats",
            },
            "Xbox 360 controller": {
                "type": "gamepad",
                "definition": "xbox-360-wired",
                "tooltip": "Create a single Xbox 360 device with 12 buttons, 6 axes and 1 hat",
            },
        }
        self.presets_widget = QDataPushButton(
            "Presets...", tooltip="Select a preset configuration for joystick or gamepad devices"
        )
        menu = QtWidgets.QMenu(self)
        for preset_name, preset_data in presets.items():
            action = menu.addAction(preset_name)
            action.setToolTip(preset_data.get("tooltip", ""))
            action.triggered.connect(
                lambda checked, preset_name=preset_name, preset_data=preset_data: self._handle_preset_selected(
                    preset_name, preset_data
                )
            )
        self.presets_widget.setMenu(menu)

        # test devices button
        self.test_devices_button = None
        if __debug__:
            self.test_devices_button = QDataPushButton(
                "Create Test Devices",
                clicked=self._create_test_devices,
                tooltip="Creates sample Maestro devices for manual testing",
            )

        self.devices_group.addWidget(
            getHContainer(
                [
                    self.presets_widget,
                    self.new_button,
                    self.test_devices_button,
                    "||",
                    self.select_none_button,
                    self.select_all_button,
                    self.delete_all_button,
                    self.clear_host_button,
                ],
                widget_only=True,
            )
        )
        layout.addWidget(self.devices_group, 1)

        # legend
        failover_widget = QtWidgets.QLabel("Failover")
        failover_widget.setToolTip("Device is designated as a failover for a vJoy device when vJoy is not installed")
        failover_widget.setStyleSheet(
            f"background-color: {self._color(failover=True, gamepad=False)}; border-radius: 6px; padding: 5px;"
        )

        mastro_widget = QtWidgets.QLabel("Normal")
        mastro_widget.setToolTip("Device is designated as a normal (non-failover) device")
        mastro_widget.setStyleSheet(
            f"background-color: {self._color(failover=False, gamepad=False)}; border-radius: 6px; padding: 5px;"
        )

        gamepad_widget = QtWidgets.QLabel("Gamepad")
        gamepad_widget.setToolTip("Device is designated as a gamepad")
        gamepad_widget.setStyleSheet(
            f"background-color: {self._color(failover=False, gamepad=True)}; border-radius: 6px; padding: 5px;"
        )

        layout.addWidget(
            getHContainer(
                ["Legend:", failover_widget, mastro_widget, gamepad_widget],
                widget_only=True,
            )
        )

        self.apply_button = QDataPushButton("Apply to Gremlin", clicked=self._apply)
        self.close_button = QDataPushButton("Close", clicked=self.close)

        for widget in (self.host_widget, self.reply_host_widget, self.port_widget, self.reply_port_widget):
            widget.textChanged.connect(self._invalidate_connection)

        self.status_bar_maestro_widget = QOnOffStatusfWidget(
            on_icon="mdi6.gamepad-variant",
            off_icon="mdi6.gamepad-variant",
            icon_size=20,
            tooltip="Maestro bridge state",
        )

        layout.addWidget(
            getHContainer(
                [
                    self.status_bar_maestro_widget,
                    "||",
                    getHContainer(
                        [self.apply_button, self.close_button],
                        widget_only=True,
                        auto_size=True,
                    ),
                ],
                widget_only=True,
            )
        )

        self._update_ui()

        # refresh on start if the bridge is connectable
        self._refresh_devices()

    def _create_test_devices(self):
        def operation():
            before_ids = {row["id"] for row in self.maestro.client.list("/maestro_definitions")}
            error = None
            try:
                self.maestro.createTestDevices()
            except Exception as exc:
                syslog.exception("MAESTRO: failed to create test devices")
                error = str(exc)
            # A later failure can leave earlier samples active. Read and publish
            # the inventory even when only part of the batch was created.
            snapshot = self._read_snapshot()
            created_ids = {row["id"] for row in snapshot["definitions"]} - before_ids
            return snapshot, created_ids, error

        def complete(outcome):
            snapshot, created_ids, error = outcome
            self._load_snapshot(snapshot)
            if created_ids:
                self.devices_changed.emit()
            if error:
                self.warning_widget.setText(error)
                self.status_widget.setText(
                    "Test device creation did not complete. The list shows the host's current devices."
                )
            else:
                self.status_widget.setText(f"Created {len(created_ids)} test devices.")

        self._submit(operation, complete, "Creating test devices...", suppress_device_changes=True)

    def _color(self, failover: bool, gamepad: bool) -> str:
        is_dark = gremlin.shared_state.is_dark_theme
        if failover:
            if is_dark:
                color = self.FAILOVER_GAMEPAD_DARK_COLOR if gamepad else self.FAILOVER_JOYSTICK_DARK_COLOR
            else:
                color = self.FAILOVER_GAMEPAD_LIGHT_COLOR if gamepad else self.FAILOVER_JOYSTICK_LIGHT_COLOR
        else:
            if is_dark:
                color = self.GAMEPAD_DARK_COLOR if gamepad else self.JOYSTICK_DARK_COLOR
            else:
                color = self.GAMEPAD_LIGHT_COLOR if gamepad else self.JOYSTICK_LIGHT_COLOR

        return color

    def _handle_host_changed(self, value: str):
        # validate the host value
        import ipaddress

        try:
            ipaddress.ip_address(value)
            self.config.maestro_osc_host = value
        except ValueError:
            MessageBoxWarning("Invalid Host", f"The host value '{value}' is not a valid IP address.")

    def _handle_preset_selected(self, preset_name: str, preset_data: dict):
        """Create the entire preset on the request worker, then attach once."""
        if self._busy:
            return
        count = preset_data.get("count", 1)
        kind = preset_data.get("type")
        if kind not in ("joystick", "gamepad") or type(count) is not int or count < 1:
            self.warning_widget.setText("Invalid Maestro device preset.")
            return
        selected_ids = set(self._selected_service_device_ids)
        if len(selected_ids) + count > GEX_MAX_DEVICES:
            self.warning_widget.setText(f"Select at most {GEX_MAX_DEVICES} Maestro targets, including the preset.")
            return
        # Copy menu data before starting the worker. No Qt widgets are read or
        # written during network requests or Windows device creation.
        axes = preset_data.get("axes", 0)
        buttons = preset_data.get("buttons", 0)
        hats = preset_data.get("hats", 0)

        def operation():
            if not self.maestro.ensureConnected():
                raise RuntimeError("The Maestro bridge is not connected.")
            client = self.maestro.client
            # Include inactive definitions and active devices owned by other
            # clients. Choose all IDs once, rather than rescanning per create.
            used_ids = {row["id"] for row in client.list("/maestro_definitions")}
            used_ids.update(row["id"] for row in client.list("/maestro_devices"))
            limit = MAX_GAMEPADS if kind == "gamepad" else GEX_MAX_DEVICES
            prefix = "gex-gp-" if kind == "gamepad" else "gex-"
            available = [f"{prefix}{n}" for n in range(1, limit + 1) if f"{prefix}{n}" not in used_ids]
            if len(available) < count:
                raise RuntimeError(f"The preset needs {count} free {kind} IDs; only {len(available)} are available.")
            planned_ids = available[:count]
            error = None
            try:
                for service_device_id in planned_ids:
                    if kind == "joystick":
                        definition = {
                            "id": service_device_id,
                            "name": service_device_id,
                            "kind": "custom",
                            "axes": axes,
                            "buttons": buttons,
                            "hats": hats,
                            "enabled": True,
                        }
                        if not save_device_definition(client, definition):
                            raise RuntimeError(
                                f"The bridge could not create {service_device_id}. See the log for details."
                            )
                    else:
                        result = client.request("/maestro_create_gamepad", service_device_id, service_device_id)
                        result.raise_for_error()
                        if not result:
                            raise RuntimeError(f"The bridge could not create {service_device_id}: {result.message}")
            except Exception as exc:
                syslog.exception("MAESTRO: preset creation did not complete")
                error = str(exc)
            # Avoid createJoystickController's per-device cache/HID refresh.
            # Read one authoritative inventory, even after partial failure.
            snapshot = self._read_snapshot()
            created_ids = {row["id"] for row in snapshot["definitions"]} & set(planned_ids)
            return snapshot, created_ids, error

        def complete(outcome):
            snapshot, created_ids, error = outcome
            self._selected_service_device_ids.update(created_ids)
            self._load_snapshot(snapshot)
            if created_ids:
                # Apply the pending selection once, using the normal worker
                # path to publish targets and save their output-slot mapping.
                self._apply()
            else:
                self.status_widget.setText("No preset devices were created.")
            if error:
                self.warning_widget.setText(f"Created {len(created_ids)} of {count} preset devices. {error}")

        self._submit(operation, complete, f"Creating {count} preset device(s): {preset_name}…", suppress_device_changes=True)

    def _handle_create_device_by_preset(self, preset_name: str, preset_data: dict):
        pass

    def _handle_port_changed(self, value: int):
        self.config.maestro_osc_port = value

    def _handle_reply_host_changed(self, value: str):
        self.config.maestro_osc_reply_host = value

    def _handle_reply_port_changed(self, value: int):
        self.config.maestro_osc_reply_port = value

    def _handle_localhost_mode_changed(self, checked: bool):
        """connection mode changed"""
        self.config.maestro_use_localhost = checked
        self._update_ui()

    def _handle_set_self_reply_host(self, widget):
        """self reply host clicked"""
        if self.config.maestro_use_localhost:
            # use localhost
            self.config.maestro_osc_reply_host = "127.0.0.1"
        else:
            # use current host IP
            self.config.maestro_osc_reply_host = getHostIpSingle()
        self.reply_host_widget.setText(self.config.maestro_osc_reply_host)

    def _handle_disconnect(self):
        self.maestro.disconnect()
        self._update_ui()

    def _handle_ping_maestro(self, widget):
        """ping maestro clicked"""
        if not self.maestro.ensureConnected():
            return
        self.maestro.ping()

    def _handle_discover_maestro(self, widget=None):
        """discover maestro clicked"""

        WorkManager().pushCursor()
        changed = False
        current_host = self.config.maestro_osc_host
        current_reply_host = self.config.maestro_osc_reply_host
        current_port = self.config.maestro_osc_port
        current_reply_port = self.config.maestro_osc_reply_port

        try:
            # discovery can take a while
            if self.maestro.discover():
                # update the ui

                config = gremlin.config.Configuration()
                changed = (
                    current_host != config.maestro_osc_host
                    or current_reply_host != config.maestro_osc_reply_host
                    or current_port != config.maestro_osc_port
                    or current_reply_port != config.maestro_osc_reply_port
                )

                if changed:
                    with (
                        QSignalBlocker(self.localhost_widget),
                        QSignalBlocker(self.host_widget),
                        QSignalBlocker(self.reply_host_widget),
                        QSignalBlocker(self.reply_port_widget),
                        QSignalBlocker(self.port_widget),
                    ):
                        self.localhost_widget.setChecked(config.maestro_use_localhost)
                        self.host_widget.setText(config.maestro_osc_host)
                        self.reply_host_widget.setText(config.maestro_osc_reply_host)
                        self.reply_port_widget.setValue(config.maestro_osc_reply_port)
                        self.port_widget.setValue(config.maestro_osc_port)
                self._update_ui()
                self._refresh_devices()
        finally:
            WorkManager().popCursor()
            if changed:
                MessageBox(prompt="Maestro configuration has been updated.")
            else:
                MessageBox(prompt="No new host was discovered.")

    @Slot()
    def _handle_select_none(self):
        """select none clicked"""
        for widget in self._selection_widgets_by_service_id.values():
            if Shiboken.isValid(widget):
                widget.setChecked(False)

    @Slot()
    def _handle_select_all(self):
        """select all clicked"""
        # Implement the logic to select all devices
        for widget in self._selection_widgets_by_service_id.values():
            if Shiboken.isValid(widget) and widget.isEnabled():
                widget.setChecked(True)

    @Slot()
    def _handle_delete_selected_devices(self):
        """delete all devices managed by GEX"""
        # count selections
        selected_count = sum(
            1
            for widget in self._selection_widgets_by_service_id.values()
            if Shiboken.isValid(widget) and widget.isChecked()
        )
        if selected_count == 0:
            MessageBoxWarning(prompt="No devices selected.")
            return
        if not self.maestro.ensureConnected():
            return
        MessageBoxYesNo(
            prompt=f"Are you sure you want to delete {selected_count} devices? Other Maestro devices can be deleted individually.",
            callback=self._delete_selected_devices,
        )

    def _delete_selected_devices(self, result: bool, data: tuple):
        """Delete the selected IDs in one worker, then publish the remaining devices."""
        if (result is not True and result != QtWidgets.QMessageBox.StandardButton.Yes) or self._busy:
            return
        # Qt widgets must be read before starting the request worker.
        selected_service_device_ids = [
            service_device_id
            for service_device_id, widget in self._selection_widgets_by_service_id.items()
            if Shiboken.isValid(widget) and widget.isChecked()
        ]
        if not selected_service_device_ids:
            return

        trace = getattr(gremlin.util, "_trace", lambda label: None)
        trace(f"maestro delete selected: {len(selected_service_device_ids)} devices")

        def operation():
            deleted, error, retained = False, None, False
            try:
                # Use explicit IDs even when every row is selected: the service's
                # vendor/product bulk command can include unselected definitions.
                for service_device_id in selected_service_device_ids:
                    trace(f"maestro delete begin {service_device_id}")
                    reply = self.maestro.deleteDevice(service_device_id, refresh=False)
                    if reply.code == "identity_retained":
                        retained = True
                    else:
                        reply.raise_for_error()
                    trace(f"maestro delete acknowledged {service_device_id}")
                    deleted = True
            except Exception as exc:
                syslog.exception("MAESTRO: failed to delete selected devices")
                error = str(exc)
            if deleted:
                trace("maestro delete refreshing native inventory")
                self.maestro.refreshDevices()
            # Reconcile successful deletions even if a later request failed.
            snapshot = self._read_snapshot()
            trace("maestro delete snapshot ready")
            return snapshot, deleted, error, retained

        def complete(outcome):
            snapshot, deleted, error, retained = outcome
            trace("maestro delete updating dialog rows")
            self._load_snapshot(snapshot)
            trace("maestro delete dialog rows updated")
            if deleted:
                self.devices_changed.emit()
            if error:
                self.warning_widget.setText(error)
                self.status_widget.setText("Deletion did not complete. The list shows the host's current devices.")
            elif not retained:
                self.status_widget.setText("Selected devices have been deleted.")
            if retained:
                self.status_widget.setText("Restart the bridge on the host to release remaining device identities.")
                self._offer_bridge_restart()

        self._submit(operation, complete, "Deleting selected devices...", suppress_device_changes=True)

    def _confirm_delete_all(self):
        client = self.maestro.client
        MessageBoxYesNo(
            title="Delete all Maestro devices",
            prompt=f"Delete every controller on {client.destination[0]}:{client.destination[1]}?",
            informative_text="This permanently deletes all saved definitions, including inactive and unchecked "
                             "devices and devices used by other clients. It also releases controller identities.",
            callback=self._delete_all_devices, data=client, parent=self,
            default_button=QtWidgets.QMessageBox.StandardButton.No,
        )

    def _delete_all_devices(self, result, data):
        if (result is not True and result != QtWidgets.QMessageBox.StandardButton.Yes) or self._busy:
            return
        if data is not None and data is not self.maestro.client:
            self.warning_widget.setText("The bridge connection changed. Refresh and try again.")
            return

        def operation():
            reply = self.maestro.deleteAll()
            if not reply and reply.code != "identity_retained":
                if reply.code == "bad_arguments":
                    raise RuntimeError("Delete All requires Maestro Bridge 0.1.11 or later.")
                reply.raise_for_error()
            return self._read_snapshot(), reply

        def complete(outcome):
            snapshot, reply = outcome
            self._load_snapshot(snapshot)
            self.devices_changed.emit()
            if not reply:
                self.warning_widget.setText(reply.message)
                self.status_widget.setText("Definitions deleted. Restart the bridge to release remaining identities.")
                self._offer_bridge_restart()
            elif snapshot["devices"] or snapshot["definitions"]:
                self.status_widget.setText("The bridge still lists devices. Review the refreshed list.")
            else:
                self.status_widget.setText("All devices have been deleted.")

        self._submit(operation, complete, "Deleting all devices...", suppress_device_changes=True)

    def _offer_bridge_restart(self):
        client = self.maestro.client
        if client is None or not client.destination[0].startswith("127."):
            return

        def confirmed(answer):
            if answer != QtWidgets.QMessageBox.StandardButton.Yes or self.maestro.client is not client:
                return

            def operation():
                import win32serviceutil

                service = "GEXMaestroBridgeService"
                pid = psutil.win_service_get(service).pid()
                if not pid or not any(
                    endpoint.laddr.port == client.destination[1]
                    for endpoint in psutil.Process(pid).net_connections(kind="udp4") if endpoint.laddr
                ):
                    raise RuntimeError("The local Windows service does not own this bridge port. Restart the bridge manually.")
                win32serviceutil.RestartService(service, waitSeconds=60)
                client.request("/maestro_ping", timeout=1, attempts=30).raise_for_error()
                return self._read_snapshot()

            def complete(snapshot):
                self._load_snapshot(snapshot)
                self.status_widget.setText("The local bridge restarted. Review the refreshed device list.")

            self._submit(operation, complete, "Restarting the local bridge…", suppress_device_changes=True)

        MessageBoxYesNo(
            title="Release Maestro identities",
            prompt="Restart the local GEX Maestro Bridge service now?",
            informative_text="Close apps using the virtual devices first. This disconnects all bridge clients "
                             "temporarily and requires service control permissions.",
            callback=confirmed, parent=self, default_button=QtWidgets.QMessageBox.StandardButton.No,
        )

    def _handle_maestro_connection_changed(self, connected: bool):
        gremlin.util.InvokeUiMethod(self._handle_maestro_connection_changed_ui, connected)

    def _handle_maestro_connection_changed_ui(self, connected: bool):
        # runs on UI thread to update the UI on a new valid connection
        self._update_ui()

    def _handle_create_device_by_index(self, widget, index: int):
        # creates or replaces a Maestro device with the given index duplicating a vjoy device
        mc = Maestro()
        if not mc.ensureConnected():
            # not available
            return

        if mc.hasDeviceAt(index):
            device = mc.getDeviceAt(index)

            def callback(result):
                if result:
                    mc.removeJoystickController(at_index=index)
                else:
                    return

            MessageBoxYesNo(
                prompt=f"A device already exists at index [{index}]:<br> Device ID: [{device.device_id}]<br>Name: [{device.name}]<br>Axis: [{device.axis_count}]<br>Buttons: [{device.button_count}]<br>Hats: [{device.hat_count}].<br>Do you want to replace it?",
                callback=self._handle_create_device,
                data=index,
            )
            return
        self._handle_create_device(True, index)

    def _handle_create_device(self, result, index: int):
        if not result:
            return
        mc = Maestro()
        if not mc.ensureConnected():
            return
        mc.createJoystickController(axis_count=8, button_count=128, hat_count=4, at_index=index)
        self._refresh_devices()

    def _settings(self):
        host, reply_host = self.host_widget.text().strip(), self.reply_host_widget.text().strip()
        port, reply_port = self.port_widget.value(), self.reply_port_widget.value()
        if (
            not host
            or not reply_host
            or port is None
            or reply_port is None
            or not 1 <= port <= 65535
            or not 1 <= reply_port <= 65535
            or port == reply_port
        ):
            raise ValueError("Enter a host, a reply interface and two different ports between 1 and 65535")
        return host, port, reply_host, reply_port

    def _invalidate_connection(self, *args):
        self._tested_settings = None
        self._update_ui()
        self.status_widget.setText("Connection settings changed. Test the connection to load this host's devices.")

    def _update_ui(self):
        """updates dialog widget state based on connection status and device availability"""
        connected = self._tested_settings is not None
        not_localhost_mode = not self.config.maestro_use_localhost
        version = self._bridge_version if connected and self.maestro.client is not None else None
        self.bridge_version_widget.setText(f"Bridge version: {version or 'Unavailable'}")

        if self.test_devices_button:
            self.test_devices_button.setEnabled(connected)

        # make IP config visible only when not in local host
        self.host_container.setVisible(not_localhost_mode)
        self.reply_host_container.setVisible(not_localhost_mode)

        idle = not self._busy
        self.connection_group.setEnabled(idle)
        self.devices_group.setEnabled(connected and idle)
        self.apply_button.setEnabled(connected and idle)

        self.close_button.setEnabled(idle)
        has_devices = bool(self._selection_widgets_by_service_id)
        self.select_all_button.setEnabled(connected and idle and has_devices)
        has_selection = any(
            Shiboken.isValid(widget) and widget.isChecked() for widget in self._selection_widgets_by_service_id.values()
        )
        self.delete_all_button.setEnabled(connected and idle and has_selection)
        self.new_button.setEnabled(connected and idle)
        self.presets_widget.setEnabled(connected and idle)

        self.status_bar_maestro_widget.setState(connected)
        self.status_bar_maestro_widget.setToolTip(
            "Maestro bridge service is running." if connected else "Maestro bridge service is stopped or not connected."
        )

    def _submit(self, operation, complete, message, *, suppress_device_changes=False, request_name : str | None= None):
        if self._busy:
            return
        self._busy = True
        wm = WorkManager()

        listener = None
        if suppress_device_changes:
            listener = gremlin.event_handler.EventListener()
            listener.pushDeviceChangeSuppression()
        self._completion = complete, listener
        self._device_reports = []
        self.warning_widget.setText("")
        self.status_widget.setText(message)
        self._update_ui()
        signals = self._signals

        def run():
            result, error = None, None
            _management_reports.items = self._device_reports
            try:
                wm.pushCursor()
                result = operation()
            except Exception as exc:
                syslog.exception("MAESTRO: dialog operation failed")
                error = str(exc)
            finally:
                del _management_reports.items
                wm.popCursor()
            signals.completed.emit(result, error)

        try:
            threading.Thread(target=run, name="Maestro dialog request", daemon=True).start()
        except Exception as exc:
            self._completed(None, str(exc))

    @QtCore.Slot(object, object)
    def _completed(self, result, error):
        (complete, listener), self._completion = self._completion, None
        reports, self._device_reports = getattr(self, "_device_reports", []), []
        try:
            if reports:
                report = "\n\n".join(dict.fromkeys(reports))
                if error and error not in report:
                    report = f"{error}\n\n{report}"
                _show_device_report(report, self)
            self._busy = False
            if error:
                self.warning_widget.setText(error)
                self.status_widget.setText("The operation did not complete. Refresh to read the host's current devices.")
            else:
                complete(result)
        finally:
            # Completion may submit Apply. Its nested suppression keeps DILL
            # changes deferred until the final selection has been published.
            if listener is not None:
                listener.popDeviceChangeSuppression()
            self._update_ui()

    def _read_snapshot(self):
        """Read the device inventory and row capabilities on the request worker."""
        snapshot = service_snapshot(self.maestro.client)
        capabilities_by_service_id = {}
        inventory_by_service_id = {d["id"]: d for d in snapshot["devices"]}
        inventory_by_service_id.update({d["id"]: d for d in snapshot["definitions"]})
        for service_device_id in inventory_by_service_id:
            caps = self.maestro.getCapabilities(service_device_id)
            if caps is not None:
                capabilities_by_service_id[service_device_id] = caps
        snapshot["capabilities"] = capabilities_by_service_id
        # Refresh the registry from the same authoritative inventory shown here.
        # Keep pending selections in the dialog separate from attached targets.
        try:
            configured_host = socket.gethostbyname(self.config.maestro_osc_host)
        except OSError:
            configured_host = None
        if self.maestro.client.destination == (configured_host, self.config.maestro_osc_port):
            self.maestro.syncBridge(snapshot=snapshot)
        return snapshot

    def _refresh_devices(self):
        try:
            settings = self._settings()
        except ValueError as error:
            self.warning_widget.setText(str(error))
            return
        retain_selection = settings == self._tested_settings
        self._tested_settings = None

        def operation():
            if not self.maestro.connected():
                self.maestro.connect()
            if not self.maestro.connected():
                syslog.warning("MAESTRO: device refresh failed - not connected")
                return None
            self.maestro.connect(*settings)
            snapshot = self._read_snapshot()
            try:
                destination = (socket.gethostbyname(settings[0]), settings[1])
            except OSError:
                destination = None
            version = self.maestro.version if self.maestro.client.destination == destination else None
            return snapshot, version

        def complete(result):
            if result is None:
                return
            snapshot, self._bridge_version = result
            self._tested_settings = settings
            if not retain_selection:
                same_host = settings[:2] == (self.config.maestro_osc_host, self.config.maestro_osc_port)
                selected_service_id_to_slot = self.config.maestro_device_map if same_host else None
                attached_service_ids = (
                    {controller.service_device_id for controller in self.maestro._controller_map.values()}
                    if same_host
                    else set()
                )
                self._selected_service_device_ids = (
                    set(selected_service_id_to_slot)
                    if selected_service_id_to_slot is not None
                    else {
                        d["id"]
                        for d in snapshot["definitions"]
                        if d["id"] in attached_service_ids or self.maestro._service_index(d["id"]) is not None
                    }
                )
            self._load_snapshot(snapshot)
            self.status_widget.setText(
                f"Connected to {settings[0]}:{settings[1]} — {len(snapshot['devices'])} active device(s)."
            )

        self._submit(operation, complete, "Testing the connection and reading devices…")

    def _load_snapshot(self, snapshot, select_service_device_id=None):
        if not snapshot:
            # no data available (can happen if the bridge is not connected)
            return
        # This inventory belongs to one service endpoint. Only its device IDs
        # are unique; display names and capabilities/profile IDs can be shared.
        self._definitions_by_service_id = {d["id"]: d for d in snapshot["devices"]}
        self._definitions_by_service_id.update({d["id"]: d for d in snapshot["definitions"]})
        self._profiles_by_profile_id = {p["id"]: p for p in snapshot["profiles"]}
        active_service_ids = {d["id"] for d in snapshot["devices"]}
        selectable_service_ids = {d["id"] for d in snapshot["definitions"] if is_valid_gex_id(d["id"])}
        self._selected_service_device_ids.intersection_update(selectable_service_ids)
        capabilities_by_service_id = snapshot.get("capabilities") or {}
        # clear the UI
        self.device_list.clear()
        self._selection_widgets_by_service_id.clear()

        failover_service_keys = {
            device.data.get("maestro_key") for device in gremlin.joystick_handling.get_maestro_failover_devices()
        }
        bridge_host, bridge_port = self.maestro.client.destination

        saved_ids = {row["id"] for row in snapshot["definitions"]}
        if self._definitions_by_service_id:
            if self.verbose:
                syslog.info("Maestro snapshot summary:")
                syslog.info(f"\tAttached devices: {len(self._definitions_by_service_id)}")
            cap: MaestroProfileInfo
            for service_device_id in sorted(self._definitions_by_service_id, key=gex_device_sort_key):
                definition = self._definitions_by_service_id[service_device_id]
                cap = capabilities_by_service_id.get(service_device_id)
                if cap is None:
                    # Saved devices remain manageable even when inactive or
                    # temporarily missing a capabilities response.
                    profile = dict(self._profiles_by_profile_id.get(definition.get("profileId"), {}))
                    profile.update(
                        name=definition.get("name", service_device_id), kind=definition.get("kind", "profile")
                    )
                    if definition.get("kind") == "custom":
                        profile.update(
                            axes=AXIS_NAMES[: definition.get("axes", 0)],
                            addressableButtons=definition.get("buttons", 0),
                            hatCount=definition.get("hats", 0),
                        )
                    cap = MaestroProfileInfo.from_dict(profile, service_device_id)
                is_gamepad = cap.type == "gamepad"
                axes = cap.axis_count
                buttons = cap.addressable_buttons
                hats = cap.hat_count
                checkbox = QDataCheckbox(
                    data=service_device_id,
                    checked=service_device_id in self._selected_service_device_ids,
                    callbackEx=self._selection_changed,
                )
                checkbox.setEnabled(service_device_id in selectable_service_ids)
                if service_device_id not in selectable_service_ids:
                    checkbox.setToolTip("This device can be deleted but cannot be attached to Gremlin.")
                self._selection_widgets_by_service_id[service_device_id] = checkbox

                gex_joystick = re.fullmatch(r"gex-[1-9][0-9]*", service_device_id) is not None and is_valid_gex_id(
                    service_device_id
                )
                # Cross-registry identity includes the endpoint; device_name is only a display name.
                service_device_key = f"maestro://{bridge_host}:{bridge_port}/{service_device_id}"
                failover = gex_joystick and service_device_key in failover_service_keys
                category = (
                    "GEX failover (active)"
                    if failover
                    else (
                        "GEX joystick (inactive)"
                        if gex_joystick
                        else "GEX gamepad (non-failover)"
                        if re.fullmatch(r"gex-gp-[1-4]", service_device_id)
                        else "Other Maestro device (non-failover)"
                    )
                )
                display_name = cap.name
                label = QDataLabel(
                    f"{display_name}  [{service_device_id}/{cap.kind}] ({category}) — {axes} axes, {buttons} buttons, {hats} hats — {'Active' if service_device_id in active_service_ids else 'Inactive'}"
                )
                label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                dark = gremlin.shared_state.is_dark_theme
                background = self._color(failover, is_gamepad)
                border = background
                foreground = "#F2F2F2" if dark else "#202020"
                label.setStyleSheet(
                    f"color: {foreground}; background-color: {background}; border: 1px solid {border}; border-radius: 6px; padding: 5px;"
                )
                label.setToolTip(
                    "Green: active GEX failover devices (gex-1 to gex-16). Blue: inactive or non-failover Maestro devices."
                )
                delete = Buttons.getDeleteWidget(data=service_device_id, callback=self._delete_clicked)
                recreate = QDataPushButton(
                    "Recreate", data=service_device_id, callback=self._recreate_clicked,
                    enabled=service_device_id in saved_ids,
                    tooltip="Reconnect this device with its saved layout and ID. Inactive devices will be enabled.",
                )
                self.device_list.addWidget(
                    getHContainer([checkbox, (label, 1), recreate, delete], right_stretch=False, widget_only=True)
                )
                if self.verbose:
                    syslog.info(
                        f"\tDevice: {display_name} [{service_device_id}] — kind: [{cap.kind}] Maestro build profile: [{cap.used_profile_name}] — type: [{cap.type}] — {axes} axes, {buttons} buttons, {hats} hats — {'Active' if service_device_id in active_service_ids else 'Inactive'}"
                    )

        else:
            self.device_list.addWidget(QDataLabel("No devices were found. Use New Device or presets to create some."))

    def _selection_changed(self, widget, checked):
        service_device_id = widget.data
        if checked:
            self._selected_service_device_ids.add(service_device_id)
        else:
            self._selected_service_device_ids.discard(service_device_id)
        self._update_ui()

    def _recreate_clicked(self, widget, service_device_id):
        client = self.maestro.client

        def confirmed(answer):
            if answer != QtWidgets.QMessageBox.StandardButton.Yes or self.maestro.client is not client:
                return

            def operation():
                result = client.request("/maestro_recreate", service_device_id, timeout=120, attempts=1)
                return self._read_snapshot(), result

            def complete(outcome):
                snapshot, result = outcome
                self._load_snapshot(snapshot)
                self.devices_changed.emit()
                if result:
                    self.status_widget.setText(f"Recreated {service_device_id} with its saved layout.")
                elif result.code == "identity_retained":
                    self.status_widget.setText("The bridge still holds this identity. Restart it on the host and retry.")
                    self._offer_bridge_restart()
                else:
                    self.status_widget.setText(f"Could not recreate {service_device_id}.")
                    self.warning_widget.setText(
                        "Recreate requires Maestro Bridge 0.1.11 or later."
                        if result.code == "bad_arguments" and "Unknown command" in (result.message or "")
                        else result.message
                    )

            self._submit(operation, complete, f"Recreating {service_device_id}…", suppress_device_changes=True)

        MessageBoxYesNo(
            title="Recreate Maestro device", prompt=f"Recreate {service_device_id} on {client.destination[0]}?",
            informative_text="This disconnects the device, resets its inputs and enables it with the same ID and saved layout.",
            callback=confirmed, parent=self, default_button=QtWidgets.QMessageBox.StandardButton.No,
        )

    def _delete_clicked(self, widget, service_device_id):
        self._delete_device(service_device_id)

    def _delete_device(self, service_device_id):
        def operation():
            reply = self.maestro.deleteDevice(service_device_id)
            if reply.code != "identity_retained":
                reply.raise_for_error()
            return self._read_snapshot(), reply

        def complete(outcome):
            snapshot, reply = outcome
            self._selected_service_device_ids.discard(service_device_id)
            self._load_snapshot(snapshot)
            self.devices_changed.emit()
            if reply.code == "identity_retained":
                self.status_widget.setText(f"Deleted {service_device_id}. Restart the bridge on the host to release its identity.")
                self._offer_bridge_restart()
            else:
                self.status_widget.setText(f"Deleted Maestro device {service_device_id}.")

        self._submit(operation, complete, "Deleting device…", suppress_device_changes=True)

    def _create_new_joystick(self):
        """Prompts for all device creation parameters and creates the device on the host."""
        dialog = MaestroNewDeviceDialog(self._profiles_by_profile_id, self._definitions_by_service_id.keys(), self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        definition = dialog.definition()
        service_device_id = definition["id"]
        include = dialog.include
        if include and len(self._selected_service_device_ids) >= GEX_MAX_DEVICES:
            self.warning_widget.setText(
                f"Gremlin supports at most {GEX_MAX_DEVICES} Maestro targets. Uncheck another device first."
            )
            include = False

        def operation():
            if not self.maestro.connected():
                syslog.warning("MAESTRO: device creation failed - no client available")
                return
            if not save_device_definition(self.maestro.client, definition, None):
                raise RuntimeError(
                    f"The Maestro service could not create {service_device_id}. Refresh to read its current devices."
                )
            return self._read_snapshot()

        def complete(snapshot):
            if not snapshot:
                # no data available (can happen if the bridge is not connected)
                return
            if include:
                self._selected_service_device_ids.add(service_device_id)
            self._load_snapshot(snapshot, service_device_id)
            self._apply()

        self._submit(operation, complete, "Creating device…", suppress_device_changes=True)

    def _create_new_gamepad(self):
        """Create a gamepad using the next free host ID."""
        controller = self.maestro.createGamepadController()
        if controller is not None:
            self._selected_service_device_ids.add(controller.service_device_id)
            self._refresh_devices()

    def _apply(self):
        if len(self._selected_service_device_ids) > GEX_MAX_DEVICES:
            self.warning_widget.setText(f"Select at most {GEX_MAX_DEVICES} Maestro targets.")
            return
        current_service_id_to_slot = self.config.maestro_device_map or {}
        service_id_to_slot = {
            service_device_id: slot
            for service_device_id, slot in current_service_id_to_slot.items()
            if service_device_id in self._selected_service_device_ids
        }
        for service_device_id in sorted(self._selected_service_device_ids, key=gex_device_sort_key):
            if service_device_id not in service_id_to_slot:
                preferred = Maestro.klass._service_index(service_device_id)
                slots = [preferred] if preferred is not None else []
                slots += list(range(GEX_MAX_DEVICES))
                service_id_to_slot[service_device_id] = next(
                    index for index in slots if index not in service_id_to_slot.values()
                )
        settings = self._tested_settings
        connected = self.maestro.connected()

        def operation():
            # A previous Apply may have disabled/closed the output transport.
            nonlocal connected
            if not connected:
                # attemp to reconnect
                self.maestro.connect(*settings)
                connected = self.maestro.connected()
            if connected:
                self.maestro.LoadActiveControllers(service_id_to_slot)
                self.maestro.populateDeviceList()
            else:
                # Keep the management connection usable while output is off.
                # Host device activation and Gremlin output are independent.
                self.maestro._stopping.set()
                with self.maestro._lock:
                    for controller in self.maestro._controller_map.values():
                        service_device_id = controller.service_device_id
                        result = self.maestro.client.request(
                            "/maestro_reset", service_device_id, timeout=0.3, attempts=1
                        )
                        if not result:
                            syslog.error(f"MAESTRO: failed to reset controller {service_device_id}: {result.message}")
                    self.maestro._controller_map.clear()
                    self.maestro._device_map.clear()
                    self.maestro._buffer_map.clear()
                from gremlin import joystick_handling

                joystick_handling.set_maestro_devices([])
            return self._read_snapshot() if self.maestro.client is not None else None

        def complete(snapshot):
            nonlocal connected
            (
                self.config.maestro_osc_host,
                self.config.maestro_osc_port,
                self.config.maestro_osc_reply_host,
                self.config.maestro_osc_reply_port,
            ) = settings
            self.config.maestro_device_map = service_id_to_slot
            self.config.maestro_device_count = len(service_id_to_slot)
            self.config.maestro_enabled = connected
            self.config.save()
            if snapshot is not None:
                self._load_snapshot(snapshot)
            else:
                self._tested_settings = None
            self.devices_changed.emit()
            self.status_widget.setText(
                f"Maestro settings saved. {len(self.maestro._controller_map)} active target(s) available in Gremlin."
            )

        self._submit(operation, complete, "Updating the Maestro target list…", suppress_device_changes=True)

    def closeEvent(self, event):
        if self._busy:
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self):
        if not self._busy:
            super().reject()
