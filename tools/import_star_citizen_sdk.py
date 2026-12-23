"""Compile a local 5.0 SDK for offline mapping. Requires grpcio-tools only at import time."""

import argparse
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from grpc_tools import protoc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path, help="Extracted Star Citizen SDK directory")
    args = parser.parse_args()
    version = (args.sdk / "SDK_VERSION.md").read_text(encoding="utf-8")
    if not re.search(r"Star Citizen Alpha 5[.]0[.]\d+", version):
        parser.error("Expected a Star Citizen Alpha 5.0 SDK")
    root = args.sdk.resolve() / "crates/sc-telemetry-proto/proto"
    target = Path(os.environ["LOCALAPPDATA"]) / "Joystick Gremlin Ex/starcitizen/sdk-5.0.pb"
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        output = Path(temp) / target.name
        result = protoc.main(["protoc", f"-I{root}", "--include_imports",
                              f"--descriptor_set_out={output}", "sc/game/telemetry/v1/api.proto"])
        if result:
            raise SystemExit(result)
        output.replace(target)
    print(f"Installed {target}. Restart Gremlin to load the offline mapping schema.")


if __name__ == "__main__":
    main()
