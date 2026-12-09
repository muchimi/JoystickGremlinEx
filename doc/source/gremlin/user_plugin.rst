User plugin API
===============

.. automodule:: gremlin.user_plugin
   :exclude-members: send_osc_trigger

Add a user plugin Python file through the **Plugins** tab of a GEX profile.
For a decorator-based plugin, declare configuration variables at module
scope so GEX can discover them.
Each plugin instance has its own saved values, accessed through the
variable's ``.value`` in runtime callbacks. Give each variable a unique,
stable label because GEX uses the label to look up the saved setting.

GEX imports plugin files to discover their names and configuration fields.
Use lifecycle callbacks for work that should start or stop with the profile.

Displaying a plugin name
~~~~~~~~~~~~~~~~~~~~~~~~

To set the title on the Plugins tab, define a top-level ``name()`` function
that returns a nonempty string::

    def name():
        return "My Plugin"

Gremlin displays the plugin's file path when a name is unavailable.

Adding an icon to an action button
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``ButtonVariable`` accepts an optional ``icon`` keyword. Supply an icon
name recognized by Gremlin, such as ``"mdi.web"``, or a Qt ``QIcon``::

    open_page = ButtonVariable(
        "Open web page", "Open the page in your default browser.",
        callback=open_browser, icon="mdi.web",
    )

Class-based plugins
-------------------

Derive from ``AbstractPluginModule`` in ``gremlin.ui.user_plugin_management``
and export the class as ``plugin_class``. Pass ``profile`` and ``instance_id``
to the base constructor. Use ``registerPanelWidget()`` to add a Qt
settings panel. The ``pluginPanelWidget`` base supplies a layout and XML
hooks for per-instance settings.

``registerTrigger()`` adds a binding prompt in **Configure Triggers**.
``registerInputItem()`` creates a ``pluginInputItem`` that users can
assign containers and actions to in **Map Plugin Inputs**. Call
``triggerInputItem()`` when the plugin's work succeeds to send a press
and release to the mapping.

Follow the folder picker, **Take screenshot** binding, and
**Screenshot saved** output in the
`ScreenSnapShot walkthrough <https://muchimi.github.io/JoystickGremlinEx/user_plugin_api/#example-using-screensnapshot>`_.

Sending an OSC trigger
----------------------

.. autofunction:: gremlin.user_plugin.send_osc_trigger

See the `User Plugin API <https://muchimi.github.io/JoystickGremlinEx/user_plugin_api/>`_
for class-based plugins, configuration variables, lifecycle and input
decorators, and the Overlay/Web page and HTTP mount APIs.
