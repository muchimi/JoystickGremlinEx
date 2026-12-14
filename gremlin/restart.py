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


"""Restart GEX after Windows releases the current instance for an app restart"""

import os
import subprocess
import sys
from pathlib import Path

import psutil


def relaunch_after_exit(working_directory, *, compiled=False):
    """Queue a fresh instance with the original arguments and working directory."""
    frozen = getattr(sys, "frozen", False)
    if compiled:
        executable, *arguments = sys.argv
    elif frozen:
        executable, arguments = sys.executable, sys.argv[1:]
    else:
        executable, arguments = sys.executable, sys.orig_argv[1:]

    program = Path(working_directory) / executable
    if not program.is_file():
        raise FileNotFoundError(program)

    pids = [os.getpid()]
    if compiled or frozen:
        try:
            parent = psutil.Process().parent()
            if parent is not None and os.path.normcase(parent.exe()) == os.path.normcase(str(program)):
                pids.append(parent.pid)
        except psutil.Error:
            pass

    powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    environment = dict(
        os.environ,
        GEX_RESTART_PIDS=",".join(map(str, pids)),
        GEX_RESTART_EXE=str(program),
        GEX_RESTART_ARGS=subprocess.list2cmdline(arguments),
        GEX_RESTART_DIRECTORY=str(working_directory),
    )
    if frozen:
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if compiled:
        environment.pop("NUITKA_ONEFILE_PARENT", None)

    # Keep command-line values in the environment so PowerShell treats them as data.
    command = """
        $ErrorActionPreference = 'Stop'
        try {
            $oldProcesses = Get-Process -Id ($env:GEX_RESTART_PIDS -split ',') -ErrorAction SilentlyContinue
            $launch = @{FilePath = $env:GEX_RESTART_EXE; WorkingDirectory = $env:GEX_RESTART_DIRECTORY}
            if ($env:GEX_RESTART_ARGS) { $launch.ArgumentList = $env:GEX_RESTART_ARGS }
            Remove-Item Env:GEX_RESTART_PIDS, Env:GEX_RESTART_EXE, Env:GEX_RESTART_ARGS, Env:GEX_RESTART_DIRECTORY -ErrorAction SilentlyContinue
            foreach ($oldProcess in $oldProcesses) {
                if (-not $oldProcess.WaitForExit(60000)) { throw 'The previous instance did not exit.' }
            }
            Start-Process @launch
        } catch {
            Add-Type -AssemblyName System.Windows.Forms
            [void][System.Windows.Forms.MessageBox]::Show($_.Exception.Message, 'GEX Restart Failed')
            exit 1
        }
    """
    subprocess.Popen(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
        cwd=working_directory,
        env=environment,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
