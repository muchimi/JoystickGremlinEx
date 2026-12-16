"""Elevate the debugpy target while retaining its original VS Code session."""

import json
import os
import runpy
import subprocess
import sys
from threading import Thread

import pywintypes
import win32api
import win32con
import win32event
import win32process
from win32com.shell import shell, shellcon


def stop_with_launcher(launcher):
    try:
        win32event.WaitForSingleObject(launcher, win32event.INFINITE)
    finally:
        launcher.Close()
    os._exit(1)


def run_target(args):
    sys.argv[:] = args
    runpy.run_path(args[0], run_name="__main__")


def main(args):
    # debugpy adds this interpreter switch after pythonArgs, where it becomes a script argument.
    if args[:2] == ["-X", "frozen_modules=off"]:
        args = args[2:]
    if args[0] == "--elevated-debug":
        if not shell.IsUserAnAdmin():
            raise SystemExit("The Maestro pipe debug process did not receive administrator rights.")
        os.environ.update(json.loads(args[2]))
        launcher = win32api.OpenProcess(win32con.SYNCHRONIZE, False, int(args[1]))
        Thread(target=stop_with_launcher, args=(launcher,), daemon=True).start()
        run_target(args[3:])
        return 0
    if os.environ.get("GEX_DEBUG_MAESTRO_PIPE") != "1" or shell.IsUserAnAdmin():
        run_target(args)
        return 0

    debug_env = {name: value for name, value in os.environ.items()
                 if name.startswith("GEX_") or name == "PYTHONPATH"}
    child_args = ["-X", "frozen_modules=off", __file__, "--elevated-debug",
                  str(os.getpid()), json.dumps(debug_env), *args]
    try:
        child = shell.ShellExecuteEx(
            fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_FLAG_DDEWAIT,
            lpVerb="runas",
            lpFile=sys.executable,
            lpParameters=subprocess.list2cmdline(child_args),
            lpDirectory=os.getcwd(),
            nShow=win32con.SW_SHOWNORMAL,
        )
    except pywintypes.error as error:
        if error.winerror != 1223:
            raise
        print("The Maestro pipe debug launch was canceled at the UAC prompt.", file=sys.stderr)
        return 1
    process = child["hProcess"]
    try:
        win32event.WaitForSingleObject(process, win32event.INFINITE)
        return win32process.GetExitCodeProcess(process)
    finally:
        process.Close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
