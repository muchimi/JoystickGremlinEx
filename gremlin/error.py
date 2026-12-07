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


import logging

syslog = logging.getLogger("system")


class GremlinError(Exception):

    """Generic exception raised for gremlin related errors.

    This class also functions as the base class for all other
    exceptions.
    """

    def __init__(self, value):
        syslog.exception(value)
        self.value = value

    def __str__(self):
        return repr(self.value)


class ProfileError(GremlinError):

    """Exception raised when an error occurs with a profile related
    operation.
    """

    def __init__(self, value):
        super().__init__(value)


class KeyboardError(GremlinError):

    """Exception raised when an error occurs related to keyboard inputs."""

    def __init__(self, value):
        super().__init__(value)


class MouseError(GremlinError):

    """Exception raised when an error occurs related to mouse inputs."""

    def __init__(self, value):
        super().__init__(value)


class MissingImplementationError(GremlinError):

    """Exception raised when a method is not implemented."""

    def __init__(self, value):
        super().__init__(value)


class VJoyError(GremlinError):

    """Exception raised when an error occurs within the vJoy module."""

    def __init__(self, value):
        super().__init__(value)


class HidGuardianError(GremlinError):

    """Exception raised when an error related to HidGuardian."""

    def __init__(self, value):
        super().__init__(value)


class PluginError(GremlinError):

    """Exception raised when an error occurs withing a user plugin."""

    def __init__(self, value):
        super().__init__(value)