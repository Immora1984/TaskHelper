import ctypes
import hashlib
import os
import subprocess
import sys
import tkinter as tk
import traceback
import time
from ctypes import wintypes
from pathlib import Path
from queue import Empty, Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from tkinter import ttk

from updater import (
    DOWNLOAD_TIMEOUT, FAILED_START, LAUNCHER_SUPPORT_ENV, READY_ENV, STARTUP_PROTOCOL,
    auto_update_enabled, install_release, installed_apps, latest_release, prune_versions, version_key,
)


STARTUP_TIMEOUT = 4
ERROR_ALREADY_EXISTS = 183
WAIT_TIMEOUT = 258
SYNCHRONIZE = 0x00100000


def kernel_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.SetDllDirectoryW.argtypes = (wintypes.LPCWSTR,)
    return kernel


def already_running(kernel, lock_path):
    try:
        with lock_path.open(encoding="utf-8") as lock:
            pid = int(lock.readline(32).strip())
    except (OSError, ValueError):
        return False
    process = kernel.OpenProcess(SYNCHRONIZE, False, pid)
    if not process:
        return False
    try:
        return kernel.WaitForSingleObject(process, 0) == WAIT_TIMEOUT
    finally:
        kernel.CloseHandle(process)


def start_app(command, ready_file=None):
    kernel_api().SetDllDirectoryW(None)
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    environment[LAUNCHER_SUPPORT_ENV] = "1"
    environment.pop(READY_ENV, None)
    if ready_file is not None:
        environment[READY_ENV] = str(ready_file)
    return subprocess.Popen([str(argument) for argument in command], cwd=command[-1].parent, env=environment)


def verify_startup(command):
    if not (command[0].parent / STARTUP_PROTOCOL).is_file():
        try:
            return start_app(command).wait(timeout=2) == 0
        except subprocess.TimeoutExpired:
            return True
    with TemporaryDirectory(
        prefix="startup-", dir=command[0].parent.parent, ignore_cleanup_errors=True,
    ) as directory:
        ready = Path(directory) / "ready"
        process = start_app(command, ready)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if ready.is_file():
                return True
            if process.poll() is not None:
                return ready.is_file()
            time.sleep(.05)
        process.terminate()
        process.wait(timeout=5)
        return False


def start_available(commands, cache):
    for command in commands:
        cached = command[0].parent.parent == cache
        try:
            if cached:
                if verify_startup(command):
                    return True
                failure = RuntimeError(f"Не запустилась версия {command[0].parent.name}")
            else:
                start_app(command)
                return True
        except (OSError, subprocess.SubprocessError) as error:
            failure = error
        record_update_error(cache.parent, failure)
        if cached:
            try:
                (command[0].parent / FAILED_START).touch()
            except OSError:
                pass
    ctypes.windll.user32.MessageBoxW(
        None, "Не удалось запустить TaskHelper. Распакуйте архив программы целиком.", "TaskHelper", 0x10,
    )
    return False


def record_update_error(data, error):
    try:
        data.mkdir(parents=True, exist_ok=True)
        (data / "update-error.txt").write_text("".join(traceback.format_exception(error)), encoding="utf-8")
    except OSError:
        pass


def find_update(version, data):
    result = Queue(maxsize=1)

    def check():
        try:
            result.put(latest_release(version))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            record_update_error(data, error)
            result.put(None)

    Thread(target=check, daemon=True).start()
    try:
        return result.get(timeout=STARTUP_TIMEOUT)
    except Empty:
        record_update_error(data, TimeoutError("GitHub release check timed out"))
        return None


def update_with_progress(release, cache, commands):
    try:
        window = tk.Tk()
    except tk.TclError as error:
        record_update_error(cache.parent, error)
        return start_available(commands, cache)
    window.title("TaskHelper")
    window.resizable(False, False)
    window.geometry(
        f"370x143+{max(0, (window.winfo_screenwidth() - 370) // 2)}"
        f"+{max(0, (window.winfo_screenheight() - 143) // 2)}"
    )
    panel = ttk.Frame(window, padding=16)
    panel.pack(fill=tk.BOTH, expand=True)
    ttk.Label(panel, text="Обновление TaskHelper…").pack(anchor=tk.W)
    bar = ttk.Progressbar(panel, maximum=100)
    bar.pack(fill=tk.X, pady=(13, 14))
    cancelled = Event()
    messages = Queue()
    started = None

    def skip():
        nonlocal started
        if started is None:
            cancelled.set()
            window.withdraw()
            started = start_available(commands, cache)

    def download():
        try:
            executable = install_release(release, cache, cancelled, lambda percent: messages.put(("progress", percent)))
        except Exception as error:
            # The installed copy is independent of the update staging directory.
            if not cancelled.is_set():
                record_update_error(cache.parent, error)
            executable = None
        messages.put(("done", executable))

    def poll():
        nonlocal started
        while True:
            try:
                kind, value = messages.get_nowait()
            except Empty:
                window.after(50, poll)
                return
            if kind == "progress":
                bar["value"] = value
            else:
                if started is None:
                    window.withdraw()
                    if value is not None:
                        started = start_available([(value,), *commands], cache)
                        if started:
                            prune_versions(cache)
                    else:
                        started = start_available(commands, cache)
                window.destroy()
                return

    ttk.Button(panel, text="Запустить текущую версию", command=skip).pack(anchor=tk.E)
    window.protocol("WM_DELETE_WINDOW", skip)
    Thread(target=download, daemon=True).start()
    window.after(50, poll)
    window.after((DOWNLOAD_TIMEOUT + 1) * 1000, skip)
    window.mainloop()
    return bool(started)


def main():
    data = Path(os.environ["LOCALAPPDATA"]) / "TaskHelper"
    cache = data / "versions"
    kernel = kernel_api()
    profile_key = hashlib.sha256(os.fsencode(str(data).casefold())).hexdigest()[:20]
    lock = kernel.CreateMutexW(None, False, f"Local\\TaskHelperUpdater-{profile_key}")
    if not lock:
        return 1
    try:
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            return 0
        frozen = getattr(sys, "frozen", False)
        base = Path(sys.executable if frozen else __file__).resolve().parent
        apps = [(version, (exe,)) for version, exe in installed_apps(base / "app", cache)]
        if not frozen:
            source_version = (base / "VERSION").read_text(encoding="ascii").strip()
            apps.insert(0, (source_version, (Path(sys.executable), base / "taskhelper.pyw")))
            apps.sort(key=lambda item: version_key(item[0]), reverse=True)
        commands = [command for _, command in apps]
        if not apps or already_running(kernel, data / "TaskHelper.lock") or not auto_update_enabled(data / "settings.ini"):
            return 0 if start_available(commands, cache) else 1
        update = find_update(apps[0][0], data)
        if update is not None and (cache / update.version / FAILED_START).exists():
            update = None
        started = update_with_progress(update, cache, commands) if update else start_available(commands, cache)
        return 0 if started else 1
    finally:
        kernel.CloseHandle(lock)


if __name__ == "__main__":
    sys.exit(main())
