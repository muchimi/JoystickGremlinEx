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

from __future__ import annotations  # deprecated with python 3.14+

import logging
import threading

from PySide6 import QtCore

syslog = logging.getLogger("system")


class AbortableThread(threading.Thread, QtCore.QObject):
    """killable thread"""

    def __init__(self, *args, **kwargs):
        # Ensure the underlying Python thread object is initialized before any
        # subclass logic or start() is used. This avoids the common runtime error
        # where a thread is started before Thread.__init__ has run.
        QtCore.QObject.__init__(self)
        eh = kwargs.pop("eh", None)
        kwargs.setdefault("daemon", True)
        threading.Thread.__init__(self, *args, **kwargs)

        if eh is None:
            import gremlin.event_handler

            eh = gremlin.event_handler.EventListener()

        eh.shutdown.connect(self.stop)
        self._stop_event = threading.Event()
        self._shutdown_requested = False
        self._initialized = True

    def start(self, *args, **kwargs):
        # Guard against accidental reuse of a partially initialized object.
        if not getattr(self, "_initialized", False):
            raise RuntimeError("AbortableThread was not fully initialized before start() was called")
        return super().start(*args, **kwargs)

    def reset(self):
        """reset the thread"""
        self._shutdown_requested = False

    def stop(self):
        self._stop_event.set()
        self._shutdown_requested = True

    def stopped(self):
        return self._shutdown_requested or self._stop_event.is_set()


class AbortableThreadX(threading.Thread):
    """killable thread"""

    def __init__(self, target=None, eh=None, *args, **kwargs):
        # Ensure the Python thread object is fully initialized before any subclass
        # logic or start() is used.
        kwargs.setdefault("daemon", True)
        threading.Thread.__init__(self, *args, target=target, **kwargs)

        if not eh:
            import gremlin.event_handler

            eh = gremlin.event_handler.EventListener()

        eh.shutdown.connect(self.stop)

        # self._stop_event = threading.Event()
        self._shutdown_requested = False
        self._initialized = True

    def start(self, *args, **kwargs):
        if not getattr(self, "_initialized", False):
            raise RuntimeError("AbortableThreadX was not fully initialized before start() was called")
        return super().start(*args, **kwargs)

    def reset(self):
        """reset the thread"""
        self._shutdown_requested = False

    def stop(self):
        # self._stop_event.set()
        self._shutdown_requested = True

    def stopped(self):
        return self._shutdown_requested
        # return self._stop_event.is_set()


def TimerEx(*args, **kwargs):
    """Global function for Timer"""
    return _TimerEx(*args, **kwargs)


class _TimerEx:
    def __init__(self, interval, target, args=None, kwargs=None):
        self._interval = interval
        self._callback = target
        self._args = args if args is not None else []
        self._kwargs = kwargs if kwargs is not None else {}
        self._timer = None
        self._is_running = False
        self._one_shot = False
        self._name = None
        self._lock = threading.RLock()
        self._generation = 0

    def _arm_timer_locked(self, generation: int):
        self._timer = threading.Timer(self._interval, self._run, args=(generation,))
        self._timer.start()

    def _run(self, generation: int):
        with self._lock:
            # Ignore stale firings from timers that were canceled/restarted.
            if generation != self._generation or not self._is_running:
                return

            one_shot = self._one_shot
            name = self._name
            if one_shot:
                self._is_running = False
                self._timer = None
            else:
                self._arm_timer_locked(generation)

        syslog.info(f"timer trigger: {name if name else ''}")
        self._callback(*self._args, **self._kwargs)

    def setName(self, name: str):
        with self._lock:
            self._name = name

    def start(self, oneshot=False):
        """starts the timer, if oneshot is set, the timer runs once and stops when it lapses, if not set, runs until canceled"""
        with self._lock:
            if self._is_running:
                return

            self._is_running = True
            self._one_shot = oneshot
            self._generation += 1
            generation = self._generation
            self._arm_timer_locked(generation)
            syslog.info(f"timer start {self._name if self._name else ''}")

    def isRunning(self) -> bool:
        with self._lock:
            return self._is_running

    def cancel(self):
        with self._lock:
            timer = self._timer
            was_running = self._is_running
            self._timer = None
            self._is_running = False
            self._generation += 1
            name = self._name

        if timer is not None:
            timer.cancel()
        if was_running or timer is not None:
            syslog.info(f"timer cancel {name if name else ''}")

    def reset(self, oneshot=False):
        syslog.info(f"timer reset {self._name if self._name else ''}")
        self.cancel()
        self.start(oneshot)


# class Lock():
#     ''' handles simple lock mechanism to work around QT threading problems with python thread locks '''

#     def __init__(self):
#         self._lock = False


#     def acquire_lock(self, block = True, timeout = 0) -> bool:

#         if block:
#             if timeout > 0:
#                 lapsed = time.time() + timeout
#                 while self._lock and lapsed < time.time():
#                     time.sleep(0.01)
#         if self._lock:
#             # timed out
#             return False

#         if not self._lock:
#             self._lock = True
#             return True
#         return False


#     def release_lock(self):
#         self._lock = False

#     def locked(self) -> bool:
#         return self._lock
