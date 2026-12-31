"""Discover iTunesDB signatures and device identity without hardcoding a GUID."""

from __future__ import annotations

import json
import os
import platform
import plistlib
import re
import subprocess
from typing import Optional

from pygpod.hash.hash72 import extract_hash72_params, read_hash_info, write_hash_info

APPLE_VENDOR_ID = 0x05AC
DEVICE_DIR = os.path.join("iPod_Control", "Device")
ITUNES_DB = os.path.join("iPod_Control", "iTunes", "iTunesDB")


def usb_serial_from_spusbhost() -> Optional[str]:
    """Serial number of the Apple iPod from macOS ``system_profiler`` JSON.

    New macOS releases report USB devices under SPUSBHostDataType; the older
    SPUSBDataType is checked as a fallback. Returns None on other platforms or
    when no iPod is connected.
    """
    if platform.system() != "Darwin":
        return None
    for data_type in ("SPUSBHostDataType", "SPUSBDataType"):
        try:
            out = subprocess.check_output(
                ["system_profiler", data_type, "-json"],
                timeout=30, stderr=subprocess.DEVNULL,
            )
            tree = json.loads(out)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        for item in _walk(tree):
            vendor = item.get("USBDeviceKeyVendorID") or item.get("vendor_id")
            if _parse_int(vendor) != APPLE_VENDOR_ID:
                continue
            name = str(item.get("_name") or "")
            product = _parse_int(item.get("USBDeviceKeyProductID") or item.get("product_id"))
            serial = str(item.get("USBDeviceKeySerialNumber") or item.get("serial_num") or "")
            if "ipod" in name.lower() or product == 0x1261:
                if re.fullmatch(r"[0-9A-Fa-f]{16}", serial):
                    return serial.upper()
    return None


def usb_serial_from_ioreg() -> Optional[str]:
    """Fallback for macOS: the Apple USB device's serial in ``ioreg``."""
    if platform.system() != "Darwin":
        return None
    try:
        out = subprocess.check_output(
            ["ioreg", "-p", "IOUSB", "-l", "-w", "0"],
            encoding="utf-8", errors="replace", timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    in_apple = False
    for line in out.splitlines():
        line = line.strip()
        if '"idVendor"' in line and "1452" in line:
            in_apple = True
        elif in_apple and '"USB Serial Number"' in line:
            value = line.split("=", 1)[-1].strip().strip('"')
            if re.fullmatch(r"[0-9A-Fa-f]{16}", value):
                return value.upper()
            in_apple = False
    return None


def discover_guid() -> str:
    """The FirewireGuid (= 16 hex USB serial) of the connected iPod."""
    guid = usb_serial_from_spusbhost() or usb_serial_from_ioreg()
    if not guid:
        raise RuntimeError(
            "no iPod found on USB. Connect it in disk mode, or pass --guid explicitly."
        )
    return guid


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _parse_int(value) -> int:
    if isinstance(value, int):
        return value
    try:
        return int(str(value).split()[0], 0)
    except (ValueError, IndexError, AttributeError):
        return 0


def read_sysinfo_guid(mountpoint: str) -> Optional[str]:
    """FirewireGuid from the iPod's SysInfo file, if present."""
    path = os.path.join(mountpoint, DEVICE_DIR, "SysInfo")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                key, _, value = line.partition(":")
                if key.strip().lower() == "firewireguid":
                    value = value.strip().replace("0x", "").replace("0X", "").upper()
                    if re.fullmatch(r"[0-9A-F]{16}", value):
                        return value
    except OSError:
        pass
    return None


def write_sysinfo_guid(mountpoint: str, guid: str) -> None:
    """Add FirewireGuid to SysInfo, preserving any other lines."""
    path = os.path.join(mountpoint, DEVICE_DIR, "SysInfo")
    lines = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        pass
    lines = [
        line for line in lines
        if line.partition(":")[0].strip().lower() != "firewireguid"
    ]
    lines.append(f"FirewireGuid: 0x{guid}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def ensure_hash_info(mountpoint: str, guid: str, db_data: bytes) -> bool:
    """Extract the device's hash72 IV/rnd from the signed DB into HashInfo.

    Returns True when the file was created; False when it already existed and
    matches the GUID. Raises RuntimeError if the database has no usable signature.
    """
    path = os.path.join(mountpoint, DEVICE_DIR, "HashInfo")
    if read_hash_info(path, guid) is not None:
        return False
    params = extract_hash72_params(db_data)
    if params is None:
        raise RuntimeError(
            "the iTunesDB has no hash72 signature and there is no HashInfo file. "
            "Sync this iPod with iTunes once, or restore its original database."
        )
    iv, rnd = params
    write_hash_info(path, guid, iv, rnd)
    return True


def diskutil_guid(mountpoint: str) -> Optional[str]:
    """Try diskutil's plist for the device serial (best effort, macOS only)."""
    if platform.system() != "Darwin":
        return None
    try:
        out = subprocess.check_output(
            ["diskutil", "info", "-plist", mountpoint], timeout=10
        )
        disk = plistlib.loads(out)
    except (OSError, ValueError, plistlib.InvalidFileException, subprocess.SubprocessError):
        return None
    for key in ("MediaSerial", "DeviceSerial", "SerialNumber"):
        value = str(disk.get(key) or "")
        value = value.replace("0x", "").upper()
        if re.fullmatch(r"[0-9A-F]{16}", value):
            return value
    return None
