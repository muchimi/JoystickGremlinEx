"""Decorators for Python modules assigned to a GEX Overlay/Web page."""


def _callback(kind, *filters):
    def decorate(function):
        callbacks = getattr(function, "__gex_overlay_callbacks__", ())
        function.__gex_overlay_callbacks__ = (*callbacks, (kind, filters))
        return function

    return decorate


def _registered_callbacks(function):
    return getattr(function, "__gex_overlay_callbacks__", ())


def on_start(function):
    """Run once when the profile starts. The handler receives a page context."""
    return _callback("start")(function)


def on_telemetry(address):
    """Call the handler with its context and the arguments at an exact address."""
    from gremlin.telemetry import _check_address

    _check_address(address)
    return _callback("telemetry", address)


def on_input(*, device_guid=None, input_type=None, identifier=None):
    """Call the handler with its context and a matching GEX input event."""
    return _callback("input", device_guid, input_type, identifier)


def on_widget_click(name):
    """Call a handler with its context when a button on the assigned page is clicked."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Specify a widget name or ID.")
    return _callback("widget_click", name)


def on_annunciator_color(name):
    """Return a lamp color or None from (ctx, state, pressed) for a named annunciator."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Specify a widget name or ID.")
    return _callback("annunciator_color", name)


def on_widget_change(name):
    """Call a handler with its context and a Fader or 2-position Rocker value."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Specify a widget name or ID.")
    return _callback("widget_change", name)
