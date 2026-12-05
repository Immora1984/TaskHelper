import ctypes
import filecmp
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import zipfile
from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory


REPOSITORY = "Immora1984/TaskHelper"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
ARCHIVE_NAME = "TaskHelper-Windows-x64.zip"
EXECUTABLE_NAME = "TaskHelperApp.exe"
FAILED_START = ".failed-start"
STARTUP_PROTOCOL = "startup-ready-v1"
READY_ENV = "TASKHELPER_STARTUP_READY"
AUTO_UPDATE_KEY = "autoUpdate"
LAUNCHER_SUPPORT_ENV = "TASKHELPER_LAUNCHER_AUTO_UPDATE"
LAUNCHER_FILENAME = "TaskHelper.exe"
LAUNCHER_PAYLOAD = "TaskHelperLauncher.exe"
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA256_PATTERN = re.compile(r"sha256:([a-f0-9]{64})")
MAX_DOWNLOAD_BYTES = 192 * 1024**2
MAX_EXTRACT_BYTES = 512 * 1024**2
DOWNLOAD_TIMEOUT = 180


class UpdateError(ValueError):
    pass


def auto_update_enabled(settings_path):
    settings = ConfigParser(interpolation=None)
    try:
        settings.read(settings_path, encoding="utf-8-sig")
        return settings.getboolean("General", AUTO_UPDATE_KEY, fallback=True)
    except (OSError, UnicodeError, ConfigError, ValueError):
        return True


def legacy_launcher(data, app_folder):
    if os.environ.get(LAUNCHER_SUPPORT_ENV) or app_folder.parent != data / "versions":
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.QueryFullProcessImageNameW.argtypes = (
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong),
    )
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(0x1000, False, os.getppid())
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.c_ulong(len(buffer))
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
            return None
        path = Path(buffer.value)
        if path.name.casefold() == LAUNCHER_FILENAME.casefold() and read_version(path.parent / "app"):
            return path
        return None
    finally:
        kernel.CloseHandle(handle)


def replace_legacy_launcher(target, payload, timeout=20):
    if filecmp.cmp(target, payload, shallow=False):
        return
    backup = target.with_name("TaskHelper.previous.exe")
    with TemporaryDirectory(prefix=".taskhelper-launcher-", dir=target.parent) as directory:
        stage = Path(directory)
        new = stage / LAUNCHER_FILENAME
        previous = stage / backup.name
        shutil.copyfile(payload, new)
        shutil.copyfile(target, previous)
        previous.replace(backup)
        deadline = time.monotonic() + timeout
        while True:
            try:
                new.replace(target)
                return
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.2)


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str


def version_key(version):
    match = VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise UpdateError("Неверный номер версии")
    return tuple(map(int, match.groups()))


def read_version(folder):
    try:
        version = (folder / "version.txt").read_text(encoding="ascii").strip()
        version_key(version)
        if (folder / EXECUTABLE_NAME).is_file() and (folder / "_internal").is_dir():
            return version
    except (OSError, ValueError):
        pass
    return None


def installed_apps(bundled, cache):
    folders = [bundled] if bundled is not None else []
    if cache.is_dir():
        folders.extend(
            folder for folder in cache.iterdir()
            if folder.is_dir() and not folder.is_symlink() and not (folder / FAILED_START).exists()
        )
    apps = []
    for folder in folders:
        version = read_version(folder)
        if version is not None and (folder == bundled or folder.name == version):
            apps.append((version, folder / EXECUTABLE_NAME))
    return sorted(apps, key=lambda item: version_key(item[0]), reverse=True)


def start_curl(url, options, stdout):
    executable = Path(os.environ["SystemRoot"]) / "System32" / "curl.exe"
    command = [
        str(executable), "--disable", "--silent", "--show-error", "--fail", "--location",
        "--proto", "=https", "--proto-redir", "=https", "--user-agent", "TaskHelper-Updater",
        *options, "--url", url,
    ]
    kernel = ctypes.windll.kernel32
    kernel.SetDllDirectoryW.argtypes = (ctypes.c_wchar_p,)
    kernel.SetDllDirectoryW(None)
    try:
        return subprocess.Popen(
            command, stdout=stdout, stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    finally:
        if getattr(sys, "frozen", False):
            kernel.SetDllDirectoryW(sys._MEIPASS)


def latest_release(current_version):
    with start_curl(RELEASE_API, [
        "--header", "Accept: application/vnd.github+json",
        "--connect-timeout", "3", "--max-time", "3.5", "--max-filesize", str(1024 * 1024),
    ], subprocess.PIPE) as process:
        response, error = process.communicate()
        if process.returncode:
            raise UpdateError(error.decode("utf-8", errors="replace").strip())
    document = json.loads(response)
    tag = document.get("tag_name", "")
    if not isinstance(tag, str) or not tag.startswith("v"):
        return None
    version = tag[1:]
    if version_key(version) <= version_key(current_version):
        return None
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{ARCHIVE_NAME}"
    for asset in document.get("assets", ()):
        if asset.get("name") != ARCHIVE_NAME or asset.get("browser_download_url") != url:
            continue
        size = asset.get("size")
        digest = SHA256_PATTERN.fullmatch(asset.get("digest") or "")
        if type(size) is int and 0 < size <= MAX_DOWNLOAD_BYTES and digest and asset.get("state") == "uploaded":
            return Release(version, url, size, digest[1])
    return None


def check_deadline(cancelled, deadline):
    if cancelled.is_set() or time.monotonic() > deadline:
        raise UpdateError("Загрузка отменена или истекло время ожидания")


def download_archive(release, path, cancelled, progress, deadline):
    check_deadline(cancelled, deadline)
    path.touch()
    with start_curl(release.url, [
        "--connect-timeout", "5", "--max-time", str(DOWNLOAD_TIMEOUT),
        "--max-filesize", str(release.size), "--output", str(path),
    ], subprocess.DEVNULL) as process:
        try:
            while process.poll() is None:
                check_deadline(cancelled, deadline)
                received = path.stat().st_size
                if received > release.size:
                    raise UpdateError("Размер архива не совпадает с релизом")
                progress(received * 100 // release.size)
                cancelled.wait(.1)
            _, error = process.communicate()
            if process.returncode:
                raise UpdateError(error.decode("utf-8", errors="replace").strip())
        finally:
            if process.poll() is None:
                process.kill()
    check_deadline(cancelled, deadline)
    checksum = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(256 * 1024):
            check_deadline(cancelled, deadline)
            checksum.update(chunk)
    if path.stat().st_size != release.size or checksum.hexdigest() != release.sha256:
        raise UpdateError("Не удалось подтвердить целостность архива")
    progress(100)


def extract_app(path, destination, cancelled, deadline):
    extracted = 0
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 10_000:
            raise UpdateError("В архиве слишком много файлов")
        for member in members:
            if not member.filename.startswith("TaskHelper/app/"):
                continue
            check_deadline(cancelled, deadline)
            relative = member.filename.removeprefix("TaskHelper/app/").rstrip("/")
            if not relative:
                continue
            parts = relative.split("/")
            if any(
                not part or part in (".", "..") or part.endswith((".", " "))
                or any(char in part for char in '\\:<>"|?*')
                or PureWindowsPath(part).is_reserved()
                for part in parts
            ) or stat.S_ISLNK(member.external_attr >> 16):
                raise UpdateError("В архиве есть недопустимый путь")
            target = destination.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            extracted += member.file_size
            if extracted > MAX_EXTRACT_BYTES:
                raise UpdateError("Распакованный архив слишком велик")
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, target.open("xb") as output:
                while chunk := source.read(256 * 1024):
                    check_deadline(cancelled, deadline)
                    output.write(chunk)


def install_release(release, cache, cancelled, progress):
    version_key(release.version)
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / release.version
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT
    with TemporaryDirectory(prefix="update-", dir=cache) as temporary:
        stage = Path(temporary)
        archive = stage / ARCHIVE_NAME
        download_archive(release, archive, cancelled, progress, deadline)
        extracted = stage / "app"
        extract_app(archive, extracted, cancelled, deadline)
        if read_version(extracted) != release.version or not (extracted / "_internal" / "taskhelper.ico").is_file():
            raise UpdateError("Архив не содержит подходящую сборку TaskHelper")
        check_deadline(cancelled, deadline)
        extracted.rename(target)
    return target / EXECUTABLE_NAME


def prune_versions(cache, keep=2):
    resolved = cache.resolve()
    installed = installed_apps(None, cache)
    for _, executable in installed[keep:]:
        target = executable.parent
        if target.resolve().parent == resolved and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
