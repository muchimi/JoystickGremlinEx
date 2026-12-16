"""Compare matching Maestro controller transactions over UDP OSC and the HID pipe."""

import argparse
from contextlib import contextmanager
from math import ceil, isclose
from pathlib import Path
import socket
from struct import pack
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter_ns, sleep

import pywintypes

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gremlin.maestro import _decode_message, _encode_message
from gremlin.maestro_hid import MaestroHidClient


def osc_bundle(*packets):
    return b"#bundle\x00" + pack(">Q", 1) + b"".join(pack(">I", len(packet)) + packet for packet in packets)


class UdpExchange:
    def __init__(self, sender, receiver, port):
        self.sender = sender
        self.receiver = receiver
        self.port = port

    def __call__(self, packet, expected):
        self.sender.sendto(packet, ("127.0.0.1", self.port))
        deadline = monotonic() + 1
        while (remaining := deadline - monotonic()) > 0:
            self.receiver.settimeout(remaining)
            reply, source = self.receiver.recvfrom(4096)
            if source[0] == "127.0.0.1":
                address, values = _decode_message(reply)
                if address in (expected, "/maestro_error"):
                    return address, values
        raise TimeoutError(f"No response for {expected}")


def checked_reply(address, values, expected):
    if address != expected:
        raise RuntimeError(f"Bridge rejected {expected}: {values}")
    return values


@contextmanager
def mock_bridge(executable, reply_port):
    with TemporaryDirectory(prefix="maestro-transport-") as folder:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        with subprocess.Popen(
            [
                str(executable.resolve()), "--mock", "--port", str(port), "--output-port", str(reply_port),
                "--Osc:ListenAddress", "127.0.0.1", "--Osc:DefinitionsPath", str(Path(folder) / "devices.json"),
                "--LocalHid:EnableControllerTraffic", "true",
            ],
            stdout=subprocess.DEVNULL,
        ) as process:
            try:
                yield process, port
            finally:
                if process.poll() is None:
                    process.terminate()


def start_mock_workload(process, udp, pipe):
    deadline = monotonic() + 10
    while process.poll() is None:
        try:
            checked_reply(*udp(_encode_message("/maestro_ping", [1]), "/maestro_pong"), "/maestro_pong")
            break
        except TimeoutError:
            if monotonic() >= deadline:
                raise
    else:
        raise RuntimeError(f"Mock Bridge exited with status {process.returncode}")

    for request_id, address, args in (
        (2, "/maestro_create_custom", ["gex-001", "Benchmark joystick", 8, 2, 1]),
        (3, "/maestro_create_gamepad", ["gex-gp-001", "Benchmark gamepad"]),
        (4, "/maestro_create", ["gex-rail", "gex-rail"]),
    ):
        checked_reply(*udp(_encode_message(address, [request_id, *args]), "/maestro_created"), "/maestro_created")

    pipe_name = f"{pipe.PIPE}.mock.{process.pid}"
    while True:
        try:
            pipe._connect_to_server(pipe_name, process.pid)
            return
        except pywintypes.error as error:
            if error.winerror not in (2, 231) or process.poll() is not None or monotonic() >= deadline:
                raise
            sleep(0.02)


def benchmark(udp, pipe, joystick, gamepad, rail, count):
    cases = (
        ("Joystick axis", f"/maestro_axis/{joystick}/X", (0.0, 1.0)),
        ("Joystick button", f"/maestro_button/{joystick}/1", (0, 1)),
        ("Joystick hat", f"/maestro_hat/{joystick}/1", (0, 1)),
        ("Gamepad stick", f"/maestro_gamepad_axis/{gamepad}/LX", (0.0, 1.0)),
        ("Gamepad button", f"/maestro_button/{gamepad}/1", (0, 1)),
        ("Rail throttle", f"/maestro_axis/{rail}/Throttle", (0.0, 1.0)),
        ("Rail feedback", "/maestro_rail_feedback", ()),
    )

    def over_pipe(packet, address):
        reply = pipe.controller(packet)
        if not reply:
            raise RuntimeError(f"No pipe reply for {address}")
        return _decode_message(reply)

    print("Round-trip milliseconds, including Bridge dispatch and readback")
    print(f"{'Workload':18} {'Transport':10} {'p50':>8} {'p95':>8} {'p99':>8}")
    exchanges = (udp, over_pipe)
    for label, address, values in cases:
        read = _encode_message(address, [] if values else [rail])
        packets = tuple(osc_bundle(_encode_message(address, [value]), read) for value in values) or (read,)
        initial = checked_reply(*udp(read, address), address) if values else []
        results = [[], []]
        try:
            # Finish each block at the same state so both transports perform the same transitions.
            if values:
                checked_reply(*udp(packets[-1], address), address)
            for block in range(ceil((count + 30) / len(packets))):
                for index in (block % 2, 1 - block % 2):
                    for packet_index, packet in enumerate(packets):
                        started = perf_counter_ns()
                        reply_address, reply_values = exchanges[index](packet, address)
                        elapsed = perf_counter_ns() - started
                        checked_reply(reply_address, reply_values, address)
                        if values:
                            if len(reply_values) != 1 or not isclose(reply_values[0], values[packet_index], abs_tol=0.001):
                                raise RuntimeError(f"Unexpected readback for {address}: {reply_values}")
                        elif len(reply_values) != 5 or reply_values[0] != rail:
                            raise RuntimeError(f"Unexpected rail feedback: {reply_values}")
                        sample = block * len(packets) + packet_index - 30
                        if 0 <= sample < count:
                            results[index].append(elapsed)
        finally:
            if initial:
                restore = osc_bundle(_encode_message(address, initial), read)
                checked_reply(*udp(restore, address), address)

        for transport, samples in zip(("UDP OSC", "Named pipe"), results):
            samples.sort()
            percentiles = [samples[ceil(percentile * count) - 1] / 1_000_000 for percentile in (0.5, 0.95, 0.99)]
            print(f"{label:18} {transport:10} " + " ".join(f"{value:8.3f}" for value in percentiles))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--mock-exe", type=Path, help="Launch an isolated mock Bridge with its own HID pipe instance.")
    modes.add_argument("--live", nargs=3, metavar=("JOYSTICK", "GAMEPAD", "RAIL"),
                       help="Exercise these active device IDs on the installed Bridge and restore their controls.")
    parser.add_argument("--port", type=int, default=8010, help="Live Bridge UDP input port.")
    parser.add_argument("--reply-port", type=int, default=8011, help="Live Bridge UDP reply port.")
    parser.add_argument("--samples", type=int, default=1000, help="Measured samples per workload and transport.")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        receiver.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        receiver.bind(("127.0.0.1", args.reply_port if args.live else 0))
        pipe = MaestroHidClient()
        try:
            if args.live:
                pipe.connect()
                benchmark(UdpExchange(sender, receiver, args.port), pipe, *args.live, args.samples)
            else:
                with mock_bridge(args.mock_exe, receiver.getsockname()[1]) as (process, port):
                    udp = UdpExchange(sender, receiver, port)
                    start_mock_workload(process, udp, pipe)
                    benchmark(udp, pipe, "gex-001", "gex-gp-001", "gex-rail", args.samples)
        finally:
            pipe.close()


if __name__ == "__main__":
    main()
