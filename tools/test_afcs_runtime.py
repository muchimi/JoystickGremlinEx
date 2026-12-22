"""AFCS writes on input change and does not use a 50 ms output timer.

Run: python tools/test_afcs_runtime.py
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets

from gremlin.ui.afcs.model import AfcsDocument, default_node
from gremlin.ui.afcs.runtime import AfcsBus, AfcsRuntime
import gremlin.joystick_handling
import gremlin.shared_state
import gremlin.util


class AfcsRuntimeWriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        self.document = AfcsDocument()
        mode = self.document.modes()[0]
        source = default_node("input", "Stick X")
        source["props"]["source_name"] = "Stick X"
        output = default_node("output", "Out X")
        output["props"]["vjoy_id"] = 2
        output["props"]["axis_id"] = 1
        mode["nodes"] = [source, output]
        mode["connections"] = [{"from": source["id"], "to": output["id"], "to_port": "in", "from_port": "out"}]
        self.document.data["modes"] = [mode]
        self.bus = AfcsBus()
        self.runtime = AfcsRuntime(self.document, self.bus)
        self.writes = []
        self.write_threads = []
        self._old_running = gremlin.shared_state.is_running
        self._old_set_axis = gremlin.joystick_handling.set_axis
        self._old_get_axis = getattr(gremlin.joystick_handling, "get_axis", None)
        self._old_get_curved = getattr(gremlin.joystick_handling, "get_curved_axis", None)
        gremlin.shared_state.is_running = True
        gremlin.joystick_handling.set_axis = self._capture_write
        gremlin.joystick_handling.get_axis = self._fail_poll
        gremlin.joystick_handling.get_curved_axis = self._fail_poll

    def tearDown(self):
        try:
            self.runtime.halt()
        except Exception:
            pass
        gremlin.shared_state.is_running = self._old_running
        gremlin.joystick_handling.set_axis = self._old_set_axis
        if self._old_get_axis is not None:
            gremlin.joystick_handling.get_axis = self._old_get_axis
        if self._old_get_curved is not None:
            gremlin.joystick_handling.get_curved_axis = self._old_get_curved

    def _capture_write(self, key, axis_id, value, update_remote=False):
        self.write_threads.append(threading.current_thread())
        self.writes.append((key, int(axis_id), float(value)))

    def _fail_poll(self, *args, **kwargs):
        raise AssertionError("AFCS runtime polled a device axis")

    def _wait_for_writes(self, timeout: float = 1.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self.writes:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.01)
        self.assertTrue(self.writes, "AFCS worker did not write")

    def _pump_until_armed(self, timeout: float = 1.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self.runtime._outputs_armed:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.01)
        self.assertTrue(self.runtime._outputs_armed, "AFCS outputs never armed after start")
        self._wait_for_writes(timeout)

    def test_runtime_has_no_output_timer(self):
        self.runtime.start(write_outputs=True)
        timer = getattr(self.runtime, "_timer", None)
        self.assertTrue(timer is None or not getattr(timer, "isActive", lambda: False)())

    def test_start_does_not_write_until_ui_pumps(self):
        self.runtime.start(write_outputs=True)
        self.assertEqual(self.writes, [])
        self.assertFalse(self.runtime._outputs_armed)
        self._pump_until_armed()
        self.assertTrue(self.writes, "AFCS did not write after profile start returned to the UI loop")

    def test_input_change_writes_on_afcs_worker(self):
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.writes.clear()
        self.write_threads.clear()
        done = threading.Event()

        def push():
            self.bus.set("Stick X", 0.42)
            self.runtime.on_input_changed()
            done.set()

        worker = threading.Thread(target=push, name="afcs-test-input")
        worker.start()
        self.assertTrue(done.wait(1.0))
        worker.join(1.0)
        self._wait_for_writes()
        key, axis_id, value = self.writes[-1]
        self.assertEqual(axis_id, 1)
        self.assertAlmostEqual(value, 0.42, places=5)
        self.assertEqual(self.write_threads[-1].name, "afcs-runtime")

    def test_runtime_does_not_poll_devices(self):
        source = (ROOT / "gremlin/ui/afcs/runtime.py").read_text(encoding="utf-8")
        self.assertNotIn("joystick_handling.get_axis(", source)
        self.assertNotIn("get_curved_axis(", source)
        self.assertNotIn("read_axis(", source)
        self.assertNotIn("read_toggle_active(", source)
        self.assertNotIn("device.get_axis(", source)
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.writes.clear()
        self.bus.set("Stick X", 0.11)
        self.runtime.on_input_changed()
        self._wait_for_writes()
        self.assertAlmostEqual(self.writes[-1][2], 0.11, places=5)

    def test_worker_write_does_not_wait_for_ui(self):
        source = (ROOT / "gremlin/ui/afcs/runtime.py").read_text(encoding="utf-8")
        self.assertNotIn("UI vJoy write timed out", source)
        self.assertNotIn("def _run_on_ui_thread", source)
        self.assertNotIn("done.wait()", source)
        self.assertNotIn("from gremlin.axis_bump import output_lock", source)
        self.assertNotIn("with output_lock:", source)
        self.assertNotIn("else 0.05\n", source)
        self.assertIn("else None", source)
        self.assertIn('name="afcs-runtime"', source)
        self.assertIn("gremlin.joystick_handling.set_axis", source)

    def test_stop_does_not_reacquire_or_write_vjoy(self):
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.writes.clear()
        self.write_threads.clear()
        gremlin.shared_state.is_running = False
        self.runtime.stop()
        QtWidgets.QApplication.processEvents()
        time.sleep(0.05)
        QtWidgets.QApplication.processEvents()
        self.assertEqual(self.writes, [])
        self.assertFalse(self.runtime._outputs_armed)
        self.assertFalse(self.runtime._zero_pending)

    def test_halt_does_not_write_outputs(self):
        self.runtime.start(write_outputs=True)
        self.writes.clear()
        gremlin.shared_state.is_running = False
        self.runtime.halt()
        QtWidgets.QApplication.processEvents()
        time.sleep(0.05)
        self.assertEqual(self.writes, [])
        self.assertFalse(self.runtime._outputs_armed)

    def test_designer_cleanup_halts_without_zeroing(self):
        source = (ROOT / "gremlin/ui/afcs/designer.py").read_text(encoding="utf-8")
        start = source.index("def _cleanup_ui(")
        block = source[start:start + 700]
        self.assertIn("self.manager.runtime.halt()", block)
        self.assertNotIn("self.manager.runtime.stop()", block)
        meters = source[source.index("def _refresh_meters_ui("):source.index("def _refresh_meters_ui(") + 700]
        self.assertNotIn("evaluate(write_outputs=False)", meters)

    def test_ui_thread_write_is_queued_off_ui(self):
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.writes.clear()
        self.write_threads.clear()
        self.assertTrue(gremlin.util.is_ui_thread())
        self.bus.set("Stick X", -0.25)
        self.runtime.on_input_changed()
        self.assertEqual(self.writes, [])
        self._wait_for_writes()
        self.assertAlmostEqual(self.writes[-1][2], -0.25, places=5)
        self.assertEqual(self.write_threads[-1].name, "afcs-runtime")

    def test_unchanged_outputs_are_not_rewritten(self):
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.bus.set("Stick X", 0.33)
        self.runtime.on_input_changed()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            if self.writes and abs(self.writes[-1][2] - 0.33) < 1e-5:
                break
            time.sleep(0.01)
        self.assertTrue(self.writes and abs(self.writes[-1][2] - 0.33) < 1e-5)
        self.writes.clear()
        self.runtime.on_input_changed()
        deadline = time.monotonic() + 0.2
        while time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            time.sleep(0.01)
        self.assertEqual(self.writes, [])

    def test_virtual_loopback_does_not_wake_runtime(self):
        source = (ROOT / "gremlin/ui/afcs/runtime.py").read_text(encoding="utf-8")
        self.assertIn("is_virtual", source)
        self.assertIn("_worker_wake.wait(_LAG_SETTLE_SEC)", source)
        self.assertNotIn("time.sleep(_LAG_SETTLE_SEC)", source)

    def test_concurrent_bus_updates_keep_last_value(self):
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.writes.clear()

        def push(value):
            self.bus.set("Stick X", value)
            self.runtime.on_input_changed()

        threads = [threading.Thread(target=push, args=(step / 10.0,)) for step in range(1, 8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(1.0)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            if self.writes and abs(self.writes[-1][2] - 0.7) < 1e-5:
                break
            time.sleep(0.01)
        self.assertTrue(self.writes, "AFCS did not write concurrent input")
        self.assertAlmostEqual(self.writes[-1][2], 0.7, places=5)

    def test_input_during_write_is_flushed_immediately(self):
        self.runtime.start(write_outputs=True)
        self._pump_until_armed()
        self.writes.clear()
        started = threading.Event()
        release = threading.Event()

        def slow_write(key, axis_id, value, update_remote=False):
            self.write_threads.append(threading.current_thread())
            self.writes.append((key, int(axis_id), float(value)))
            if abs(float(value) - 0.2) < 1e-5:
                started.set()
                release.wait(1.0)

        gremlin.joystick_handling.set_axis = slow_write
        self.bus.set("Stick X", 0.2)
        self.runtime.on_input_changed()
        self.assertTrue(started.wait(1.0), "AFCS did not start the first write")
        self.bus.set("Stick X", 0.8)
        self.runtime.on_input_changed()
        release.set()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            QtWidgets.QApplication.processEvents()
            if self.writes and abs(self.writes[-1][2] - 0.8) < 1e-5:
                break
            time.sleep(0.01)
        self.assertTrue(self.writes and abs(self.writes[-1][2] - 0.8) < 1e-5)
        self.assertEqual(self.write_threads[-1].name, "afcs-runtime")


if __name__ == "__main__":
    unittest.main()
