# Advanced Scripting

Scripting in GremlinEx (GEX) requires at least a basic understanding of Python programming and the Python language.  As such it is an advanced feature.

The plugin reference covers configuration variables, input and lifecycle decorators, OSC triggers, and custom HTTP pages. [User Plugin API](user_plugin_api.md)

ScreenSnapShot shows how to define a settings panel, register a user-configured binding, and expose an input users can map to actions. [ScreenSnapShot walkthrough](use_cases_and_solutions.md#screenshot-plugin)

## Script an Overlay/Web page

Use a Python backing module to change a panel while the profile is running. Attach the file to a page under **Canvas → Python module**. Use the **Plugins** tab for profile-wide input mappings and automation.

![Overlay/Web Canvas inspector showing Python module with Choose and Clear.](assets/overlay-python-module.png)

### Drive a gauge with a Web fader

[See Drive a gauge with a Web fader in Use Cases and Solutions](use_cases_and_solutions.md#drive-a-gauge-with-a-web-fader).

### Other events and widget changes

- Use `@on_widget_click(name)` for a Web button and `@on_widget_change(name)` for a fader or two-position rocker. Use `@on_telemetry(address)` for an exact telemetry address or `@on_input(...)` for matching controller or keyboard events.
- Use `ctx.find_page(name_or_id)` to look up another page. A widget handle can show or hide a widget, update its label or style, or set a gauge needle’s range. A Web button can link to another page with `widget.link_to(page_name_or_id)`.
- Published values feed bindings on the page that owns the module. Live widget changes clear when the profile stops. After editing the Python file, restart the profile to reload it. When sharing an overlay package, include the Python file separately so the recipient can assign it.

[Overlay/Web Backing Module API reference](overlay_module_api.md#api-reference) · [Two-page demo](use_cases_and_solutions.md#run-the-two-page-demo) · [Thermometer example](use_cases_and_solutions.md#build-a-thermometer-with-a-fader-and-two-rockers) · [Gauge Designer User Guide](gauge_designer_user_guide.md)

## Plugins

Plugins are the core of the GEX extensible architecture.  Plugins are written in Python and will be loaded and executed by the GEX runtime.
When GEX runs, it will scan specific folders for plugins and make them available to a profile.

There are three plugin types supported:

- Container plugin - a plugin that contains actions.  GEX comes with a set of delivered container plugins.
- Action plugin - a plugin that defines mapping functionality, such as keyboard, mouse, or [Virtual Remap](actions/map_to_virtual_user_guide.md).   GEX comes with a set of delivered actions.
- User plugins extend a profile with Python callbacks, configuration panels and mappable inputs. [Build a plugin device with Step Dial](plugins/writing_a_plugin.md) or consult the [User Plugin API](user_plugin_api.md).

## When to use a user plugin

A user plugin is typically for:

- to add very specialized behaviors not otherwise available via delivered containers and actions for which a general action/container does not exist
- to easily solve complex logic issues that are more difficult or inefficient or impractical in delivered containers/actions/conditions : if you need to use a lot of conditions and modes - you may want to consider a user plugin instead.
- to access the full functionality of the Python libraries driven by GEX input triggers

## Requirements

Plugins should be written for the same version of Python and dependent libraries used by GEX.  GEX will load these modules at runtime.  As of this writing, GEX runs in Python 3.13.x, so you would, for example, not be able to use Python 3.14.x specific features in a user plugin.

Visual Studio Code with the Python extensions is the recommended development environment for user plugins.   You can debug user plugins by running GEX in script mode from source and it will work with breakpoints and the debugger.  This will require the setup of the supporting GEX libraries and dependencies if you intend to debug/trace through your plugin as described in the [resources guide](resources.md#required-modules).

For simple editing, any text editor will work, however VSCode is recommended for Python editing as it's what GEX uses and is setup for.

Plugins will also need to handle external dependencies that are not part of the GEX distribution with care, as GEX will not include them in the packaged version.  How to accomplish this is beyond the scope of this document as it would require re-packaging GEX and is only for developers/modders.

Is is recommended to stay away from UI elements in a user plugin but it is completely possible to leverage the QT library inside a user plugin.  A user interface for a plugin is a very advanced feature and at this point, you are most likely considering a custom action or container plugin rather than a user plugin.  If this is the case, the source code for actions/containers should be examined as they require a very specific structure to be loaded and executed.

`ButtonVariable` (plugin variable type Action) can add a launch button to the Plugins tab configuration panel. The shipped [overlay](obs_overlay.md) plugin uses this to switch to the Overlay tab.

## Load behavior

A user plugin is loaded whenever a profile starts.  This will identify any exceptions/errors in the plugin when the profile starts.

![warning](assets/warning.png) Imported Python packages by a user plugin, including for example another python source file, once imported will not get re-imported again because of the way the Python importer and package resolver works.  This is not a GEX limitation - it is a behavior of the Python interpreter.  To reload an imported package, GEX needs to exit and restart, and run a profile once to load the plugin with the import reference.


## General structure of a plugin

A user plugin is, and should be, in most cases, a single python (.py) file.

There are use-cases if you have multiple plugins to have for example a configuration file containing data for your devices that are shared by multiple plugins to avoid repeating the information in every file.

## Plugin file location

The .py file for your plugin should be in the same folder containing the profile.

## Attaching a plugin to a profile

Plugins are attached to a profile on a per profile basis.  This is done via the Plugins tab in the device list in GEX.  Usually the Plugins tab is the very last tab.
As with modes, the plugins tab may not be available until if the profile is saved.  This is because, as with modes, the data is stored in the profile file itself so the file must exist.

![Plugins tab showing Add Plugin at the lower right of the module list.](assets/profile-plugins-tab.png)

### Sample code

[See Map a mode-aware joystick with a Python plugin in Use Cases and Solutions](use_cases_and_solutions.md#mode-aware-joystick-plugin).

## Generating Python device headers


For convenience, GEX can automatically generate the relevant Python constants and variables needed to hook devices.
GEX will generate this for your complete device list.  This is done from the Device Information window in the tools menu.
The 'Generate plugin script header' button will place the relevant Python code into the clipboard that can be pasted into the plugin.  This will contain all required definitions and GUIDs.

## Advanced sample plugin - hook any input event (no decorators)

[See Handle any input event in a Python plugin in Use Cases and Solutions](use_cases_and_solutions.md#advanced-sample-plugin-hook-any-input-event-no-decorators).
