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
"""Deployment version checks without building or contacting GitHub.

Run: python tools/test_deploy_version.py
"""

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import upload_release
from create_version import create_version_file, read_version_metadata


class DeployVersionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="Gremlin deploy checks ")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.version_file = self.root / "gremlin" / "version.py"
        self.version_file.parent.mkdir()
        self.write_version("m77T93")

    def write_version(self, build):
        self.version_file.write_text(
            'raise RuntimeError("Do not import application startup")\n'
            'APPLICATION_NAME = "GremlinEx"\n'
            f'APPLICATION_BASE = "{build}"\n'
            'APPLICATION_MAIN = "1.0ex"\n'
            'APPLICATION_EXE = "gremlinex.exe"\n'
            'APPLICATION_VERSION = f"{APPLICATION_MAIN} ({APPLICATION_BASE})"\n',
            encoding="utf-8-sig",
        )

    def artifacts(self, build):
        assets = (
            self.root / "dist" / f"gremlinEx_1_0_{build}.zip",
            self.root / "dist" / "installer" / f"GremlinEx-Setup-1.0ex-{build}.exe",
        )
        for asset in assets:
            asset.parent.mkdir(parents=True, exist_ok=True)
            asset.write_bytes(b"test artifact")
        return assets

    def run_uploader(self, *arguments):
        select_assets = upload_release.build_assets
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", ["upload_release.py", *arguments]),
            patch.object(upload_release, "build_assets", side_effect=lambda: select_assets(self.root)),
            patch.object(upload_release, "github_token") as token,
            patch.object(upload_release, "GitHubRelease") as github,
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            result = upload_release.main()
        return result, output.getvalue(), errors.getvalue(), token, github

    def test_upload_selects_source_version_despite_stale_unpacked_executable(self):
        old_assets = self.artifacts("m77T92")
        expected = self.artifacts("m77T93")
        executable = self.root / "dist" / "gremlinEx" / "gremlinEx.exe"
        executable.parent.mkdir()
        executable.write_bytes(b"old or unreadable executable")
        self.assertEqual(upload_release.build_assets(self.root), expected)
        self.assertTrue(all(asset.exists() for asset in old_assets))

    def test_push_only_does_not_require_the_unpacked_executable(self):
        expected = self.artifacts("m77T93")
        self.assertEqual(upload_release.build_assets(self.root), expected)

    def test_missing_current_build_stops_before_credentials_or_github(self):
        self.artifacts("m77T92")
        result, _, errors, token, github = self.run_uploader()
        self.assertEqual(result, 1)
        self.assertIn("1.0ex (m77T93)", errors)
        self.assertIn("gremlinEx_1_0_m77T93.zip", errors)
        self.assertIn("GremlinEx-Setup-1.0ex-m77T93.exe", errors)
        self.assertIn("Run deploy.bat", errors)
        token.assert_not_called()
        github.assert_not_called()

    def test_empty_current_artifact_is_rejected(self):
        assets = self.artifacts("m77T93")
        assets[1].write_bytes(b"")
        with self.assertRaisesRegex(FileNotFoundError, "missing or empty"):
            upload_release.build_assets(self.root)

    def test_letter_suffix_is_preserved(self):
        self.write_version("m77T93A")
        expected = self.artifacts("m77T93A")
        self.assertEqual(upload_release.build_assets(self.root), expected)

    def test_other_release_series_is_rejected(self):
        self.write_version("m78T1")
        with self.assertRaisesRegex(ValueError, "Expected an M77 test build"):
            upload_release.build_assets(self.root)

    def test_preview_reports_both_artifacts_without_contacting_github(self):
        assets = self.artifacts("m77T93")
        result, output, errors, token, github = self.run_uploader("--check-assets")
        self.assertEqual(result, 0, errors)
        for asset in assets:
            self.assertIn(str(asset), output)
        token.assert_not_called()
        github.assert_not_called()

    def test_publish_receives_only_the_current_version(self):
        self.artifacts("m77T92")
        assets = self.artifacts("m77T93")
        result, _, errors, token, github = self.run_uploader()
        self.assertEqual(result, 0, errors)
        token.assert_called_once_with()
        client = github.return_value
        client.publish.assert_called_once_with(client.release.return_value, assets)

    def test_uploader_accepts_either_published_release_type_for_the_m77_tag(self):
        client = upload_release.GitHubRelease("test-token")
        published = {"tag_name": "m77_series", "draft": False, "immutable": False}
        for prerelease in (False, True):
            with self.subTest(prerelease=prerelease):
                release = published | {"prerelease": prerelease}
                with patch.object(client, "request", return_value=release) as request:
                    self.assertEqual(client.release(), release)
                    request.assert_called_once_with("GET", "/repos/muchimi/JoystickGremlinEx/releases/tags/m77_series")

        for overrides in ({"draft": True}, {"tag_name": "other"}, {"immutable": True}):
            with self.subTest(overrides=overrides), patch.object(client, "request", return_value=published | overrides):
                with self.assertRaises(ValueError):
                    client.release()

    def test_resource_and_upload_use_the_same_version_metadata(self):
        self.write_version("m77T93A")
        metadata = read_version_metadata(self.version_file)
        resource = create_version_file(self.root / "version.txt", self.version_file).read_text(encoding="utf-8")
        self.assertEqual(metadata["APPLICATION_VERSION"], "1.0ex (m77T93A)")
        self.assertIn("filevers=(1, 0, 77, 93)", resource)
        self.assertIn("StringStruct('ProductVersion', '1.0ex (m77T93A)')", resource)

    def run_example_copy(self, install, profile):
        runner = self.root / "run-examples.ps1"
        runner.write_text(
            "param($Helper, $Program)\n"
            "function Get-ItemProperty($LiteralPath, $ErrorAction) { @{} }\n"
            "& $Helper -Program $Program -InstallExamples\n"
            "exit $LASTEXITCODE\n",
            encoding="ascii",
        )
        command = [
            "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(runner),
            "-Helper", str(ROOT / "installer" / "overlay-settings.ps1"),
            "-Program", str(install / "gremlinEx.exe"),
        ]
        return subprocess.run(command, env=os.environ | {"USERPROFILE": str(profile)}, capture_output=True,
                              text=True, timeout=30)

    @unittest.skipUnless(os.name == "nt", "Windows setup helper")
    def test_demo_copy_creates_profile_and_installs_complete_examples(self):
        install = self.root / "Install"
        profile = self.root / "Profile"
        examples = install / "_internal" / "examples"
        examples.mkdir(parents=True)
        files = {
            "Fenix A320 FCU.gexoverlay": b"bundled demo",
            "plugins/starcitizen/SC Cockpit.gexoverlay": b"live cockpit",
            "plugins/starcitizen/SC Flight Operations.gexoverlay": b"flight operations",
            "plugins/starcitizen/SC Ex Example.gexoverlay": b"telemetry",
            "plugins/starcitizen/star_citizen_panel.xml": b"Star Citizen demo",
            "plugins/starcitizen/star_citizen_panel.json": b"Star Citizen sidecar",
            "a320_gear_lights_demo.py": b"backing file",
            "Overlay Demo Profile/Overlay Demo.xml": b"profile",
            "Overlay Demo Profile/Overlay Demo.json": b"sidecar",
            "Overlay Demo Profile/artwork/face.svg": b"artwork",
        }
        for relative, content in {**files, "__pycache__/stale.pyc": b"cache"}.items():
            path = examples / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

        installed = profile / "Joystick Gremlin Ex" / "examples"
        for _ in range(2):
            result = self.run_example_copy(install, profile)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({p.relative_to(installed).as_posix() for p in installed.rglob("*") if p.is_file()},
                             set(files))
            for name, content in files.items():
                self.assertEqual((installed / name).read_bytes(), content)

        # An edited profile stays paired with its sidecar and the bundled set is copied together.
        profile_xml = installed / "Overlay Demo Profile" / "Overlay Demo.xml"
        profile_xml.write_bytes(b"user's profile")
        for _ in range(2):
            result = self.run_example_copy(install, profile)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(profile_xml.read_bytes(), b"user's profile")
            bundled = installed / "Bundled examples"
            for name, content in files.items():
                self.assertEqual((bundled / name).read_bytes(), content)
            self.assertFalse((installed / "Bundled examples (2)").exists())

    @unittest.skipUnless(os.name == "nt", "Windows setup helper")
    def test_demo_copy_reports_missing_source_and_blocked_profile_folder(self):
        install = self.root / "Install"
        profile = self.root / "Profile"
        result = self.run_example_copy(install, profile)
        self.assertEqual(result.returncode, 1)
        self.assertIn("examples", result.stderr)
        self.assertFalse((profile / "Joystick Gremlin Ex").exists())

        examples = install / "_internal" / "examples"
        examples.mkdir(parents=True)
        (examples / "Panel.gexoverlay").write_bytes(b"panel")
        profile.mkdir(exist_ok=True)
        blocker = profile / "Joystick Gremlin Ex"
        blocker.write_bytes(b"not a folder")
        result = self.run_example_copy(install, profile)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Joystick Gremlin Ex", result.stderr)
        self.assertEqual(blocker.read_bytes(), b"not a folder")

    @unittest.skipUnless(os.name == "nt", "Windows batch script")
    def test_deploy_push_only_checks_current_source_version(self):
        for name in ("deploy.bat", "upload_release.py", "create_version.py"):
            shutil.copyfile(ROOT / name, self.root / name)
        self.artifacts("m77T92")
        environment = os.environ.copy()
        environment.update(PYTHON_EXE=sys.executable, GH_TOKEN="test-token", GITHUB_TOKEN="test-token")
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "deploy.bat", "--push-only"],
            cwd=self.root, env=environment, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("m77T93", result.stderr)
        self.assertIn("Run deploy.bat", result.stderr)
        self.assertIn("GitHub publishing failed", result.stdout)
        self.assertNotIn("Building GremlinEx executable", result.stdout)


if __name__ == "__main__":
    unittest.main()
