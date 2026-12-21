"""Select this file in Star Citizen > Settings > Telemetry module.

With OSC output enabled, send the current landing gear state on first read
and on changes. An independent GEX decorator logs profile mode changes.
"""

import logging

from lxml import etree

from gremlin.input_devices import gremlin_mode
from gremlin.telemetry import TelemetryArgs, TelemetryCommand, TelemetryModule


class GearMonitor(TelemetryModule):
    address = "/cockpit/gear"

    def from_xml(self, node: etree._Element, data=None, extra_data=None) -> None:
        self.address = node.get("address", self.address)

    def to_xml(self, parent_node: etree._Element) -> None:
        parent_node.set("address", self.address)

    def profile_start(self) -> None:
        self.gear = None

    @gremlin_mode()
    def mode_changed(self, mode: str) -> None:
        logging.getLogger("system").info("Gear monitor mode %s", mode)

    def telemetry_changed(self, command: TelemetryCommand, args: TelemetryArgs | None) -> None:
        if command.path == "gear":
            self.gear = args[0] if args else None
            if self.gear is not None:
                self.send_osc(self.address, self.gear)

    def profile_stop(self) -> None:
        self.gear = None
