# GremlinEx setup

`deploy.bat` builds the portable package and bundled Inno Setup installer.
Compile `GremlinEx.iss` without `/DBundledBuild` for the online release selector.

First build the Release configuration of `gremlinex.sln` in the sibling
`JoystickGremlinBridge` checkout. It copies `GremlinExModule.wasm` to GEX's
`dist\wasm` folder. `deploy.bat` includes that file in the portable ZIP, and both
installers embed it for the optional MSFS task.

Run `deploy_installer.bat` from the repository root to build only the bundled
installer using the existing `dist\gremlinEx` package. It writes the installer
to `dist\installer`; its version comes from `dist\gremlinEx\gremlinEx.exe`.
Build the application package with `deploy.bat` first when it needs updating.
The script finds Inno Setup 6 or 7 automatically, or uses the compiler selected
with `set "ISCC_EXE=C:\path\to\ISCC.exe"`.

`deploy.bat --push` builds and uploads both artifacts. `deploy.bat --push-only`
uploads the existing artifacts for the version in `gremlin/version.py`; it fails
if that version's ZIP or installer is missing, even when older builds exist.
Run `python upload_release.py --check-assets` to check the selected files locally
without contacting GitHub.

Both installers offer unchecked tasks for optional dependencies:

- HidHide is offered when its driver/service and installer dependency registration are absent.
- GEX Maestro Bridge is offered when it is missing. For an installed Bridge, Setup compares its version with the latest stable release and offers an optional upgrade when a newer x64 installer is available. The task shows both version numbers and targets the detected Bridge folder, including custom service and console locations. vJoy detection shows a warning and leaves the Bridge task available.

Both installers also offer an unchecked **GremlinEx WASM module** task when they
find a Community folder for Microsoft Flight Simulator 2020 or 2024 under the
Windows account that launched Setup. Detection uses the Steam, Microsoft Store,
and MSFS 2020 retail-disc package paths, including custom paths from UserCfg.opt.
For MSFS 2024 it also checks Community2024. If both folders are present, Setup
updates the existing GEX package where it lives or uses Community for a fresh
install. Close MSFS before Setup installs the module. The task combines the
bundled package assets with the compiled Release WASM in each detected location. It
leaves linked GEX packages for the add-on manager to update. GremlinEx uninstall
leaves the simulator add-on installed.

When a WASM file is already present, the task requires a newer file timestamp
and rejects older module versions. The installed manifest uses the version
compiled into the WASM from the bridge project's `Module.hh`. A legacy WASM
without the version marker is checked by timestamp.

Both setup and application startup confirm vJoy availability by calling
`vJoyEnabled()` through `vJoyInterface.dll` and finding at least one defined
device in slots 1–16 with `GetVJDStatus()`. Owned, free, and busy devices count;
the checks do not acquire devices. Registry entries and cached flags alone do
not count as an installed driver. Setup includes a matching x86 probe DLL for
its x86 process; merely loading that DLL is not a positive result.

Selected installers run sequentially after GremlinEx is installed and before its launch option runs. They are independent installations: GremlinEx uninstall does not remove them. Cancellation or download/install failure leaves GremlinEx installed. Restart requests are passed back to GremlinEx setup, and automatic dependency reboots are suppressed.

Downloads use the latest stable x64 setup from the official repositories:
[HidHide](https://github.com/nefarius/HidHide/releases) and
[GEX Maestro Bridge](https://github.com/muchimi/GEXMaestroBridgeService/releases).
An Internet connection and a published setup asset are required for downloads.
HidHide device hiding and application permissions remain configured through HidHide.
Configure Maestro devices through the bridge and GremlinEx's Maestro tools after installation.

GremlinEx also checks virtual output providers at startup. Missing or unusable vJoy DLLs do not terminate the application. A connected Maestro bridge can provide virtual output instead. When neither provider is available and neither vJoy nor the bridge is installed locally, GremlinEx offers to download and install the bridge using this same helper. Declining, cancelling, or a failed installation leaves GremlinEx open with virtual joystick output unavailable. An installed but stopped or disabled bridge produces a configuration warning instead of another installation offer. Successful setup enables Maestro and attempts to connect; a requested restart is reported without restarting Windows automatically.

The bridge release must contain `GEXMaestroBridgeSetup-<version>-x64.exe`, matching the bridge project's Inno Setup output name. HidHide releases must contain `HidHide_<version>_x64.exe`. Source archives and unrelated assets are ignored; missing or ambiguous setup assets produce an optional-install failure.

Both installers check **Enable Overlay and Web services** by default. Setup saves
both settings for the Windows account that launched it and checks the configured
default HTTP port (9100 on a fresh configuration). If needed, it adds an inbound
TCP rule for the installed GremlinEx executable from the local subnet on Private
networks. Clear the task to disable both settings and skip the firewall check.

Managed setup checks **Install examples in your GremlinEx profile folder** by
default. It copies all demo panels, their Python backing files, and the complete
**Overlay Demo Profile** with its JSON and artwork into the profile folder’s
`examples` subfolder. The default location is
`%USERPROFILE%\Joystick Gremlin Ex\examples`. Setup creates missing folders and
uses the version-specific profile folder when enabled.

If an existing example differs from the bundled version, Setup keeps the
existing files and installs a complete set under `examples\Bundled examples`
or a numbered variant. If the copy fails, Setup reports it and the bundled
examples remain available under `_internal\examples` in the installation folder.
That same location is available when the option is cleared and in the portable
ZIP. Open `Overlay Demo Profile\Overlay Demo.xml` to use the standalone profile.

Silent setup leaves optional dependencies and simulator add-ons unchecked. Select
them explicitly with `/TASKS="overlayweb,demopanels,hidhide,maestrobridge,msfswasm"`.
Selected child installers then also run silently. Omit `overlayweb` or `demopanels`
from an explicit task list to disable the corresponding feature.
The online installer's **Extract portable copy** button only extracts files (and the existing optional FFmpeg download); it skips optional installers, including the WASM module.
