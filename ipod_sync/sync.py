"""Idempotent sync engine for disk-mode iPods (iPod Classic and friends)."""

from __future__ import annotations

import logging
import os
import shutil

import pygpod
from pygpod.hash.checksum import detect_checksum_type
from pygpod.hash.hash58 import compute_hash58
from pygpod.hash.hash72 import compute_hash72, extract_hash72_params

from .device import (ITUNES_DB, ensure_hash_info, read_sysinfo_guid,
                     write_sysinfo_guid)
from .library import display_name, scan_library
from .model import APPLEDOUBLE_PREFIX, MANAGED_MARKER, Plan, Report, TrackInfo

# pygpod copies with shutil.copy2, whose copystat() -> chflags() fails with
# EINVAL on a FAT32 volume *after* the data has been copied. Patch it in one
# place so callers do not have to know about macOS xattrs.
shutil.copy2 = shutil.copyfile


# Those two messages are expected on a Classic whose SysInfo has no
# ModelNumStr; they are explained in the README and verified by --verify.
for _name in ("pygpod", "pygpod.model.artwork_manager"):
    logging.getLogger(_name).setLevel(logging.ERROR)


def parse_managed(title: str) -> str | None:
    """Stable source key embedded in a track title, or None for foreign tracks."""
    if not title or MANAGED_MARKER not in title:
        return None
    return title.rsplit(MANAGED_MARKER, 1)[1] or None


def clean_title(title: str) -> str:
    return title.rsplit(MANAGED_MARKER, 1)[0] if MANAGED_MARKER in title else title


def current_tracks(db) -> dict[str, object]:
    """Managed key -> pygpod Track, for tracks this tool owns."""
    out = {}
    for track in db.tracks:
        key = parse_managed(track.title or "")
        if key:
            out[key] = track
    return out


def metadata_fingerprint(track, info: TrackInfo) -> bool:
    """True when the track on the iPod already carries ``info``'s metadata."""
    checks = (
        ("artist", track.artist), ("album", track.album),
        ("albumartist", track.albumartist), ("genre", track.genre),
        ("composer", track.composer), ("year", track.year),
        ("track_number", track.track_number), ("total_tracks", track.total_tracks),
        ("cd_number", track.cd_number), ("total_cds", track.total_cds),
    )
    return all(getattr(info, name) == (value or 0 if isinstance(value, int) else (value or ""))
               for name, value in checks)


def plan(db, music_dir: str, exts=()) -> tuple[Plan, dict[str, TrackInfo]]:
    """Diff source library against the iPod's managed tracks (read-only)."""
    source = scan_library(music_dir, exts) if exts else scan_library(music_dir)
    existing = current_tracks(db)
    result = Plan()
    for key, info in source.items():
        track = existing.get(key)
        if track is None:
            result.added.append(info)
        elif not metadata_fingerprint(track, info):
            result.changed.append(info)
        else:
            result.unchanged += 1
    result.removed = sorted(set(existing) - set(source))
    return result, source


def update_track_metadata(track, info: TrackInfo) -> None:
    """Apply metadata in place through pygpod Track setters."""
    for name in ("title", "artist", "album", "albumartist", "genre", "composer",
                 "year", "track_number", "total_tracks", "cd_number", "total_cds"):
        value = getattr(info, name)
        if hasattr(track, name):
            setattr(track, name, value)
    # pygpod Track.title includes the marker; restore the managed identity.
    track.title = info.title + MANAGED_MARKER + info.key


def re_sign(dbpath: str, guid: str) -> bool:
    """Refresh both signatures the Classic firmware checks; True if bytes changed.

    pygpod signs hash72 for an unidentified model, but leaves the hash58 HMAC
    from the previous database. Recomputing both is order-independent: each
    zeroes its own signature area before hashing.
    """
    with open(dbpath, "rb") as f:
        data = f.read()
    scheme = detect_checksum_type(data)
    if scheme == "HASH72":
        params = extract_hash72_params(data)
        if params is not None:
            iv, rnd = params
            data = compute_hash72(data, iv=iv, random_bytes=rnd)
    if guid:
        data = compute_hash58(data, guid)
    with open(dbpath, "rb") as f:
        current = f.read()
    if data == current:
        return False
    with open(dbpath, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return True


def clean_apple_double(mountpoint: str) -> int:
    """Remove macOS AppleDouble sidecars from the iPod's control directory."""
    root = os.path.join(mountpoint, "iPod_Control")
    removed = 0
    for directory, _dirs, files in os.walk(root):
        for name in files:
            if name.startswith(APPLEDOUBLE_PREFIX):
                try:
                    os.unlink(os.path.join(directory, name))
                    removed += 1
                except OSError:
                    pass
    return removed


def sync(mountpoint: str, music_dir: str, guid: str | None = None,
         dry_run: bool = False, exts=()) -> Report | tuple[Report, Plan]:
    """Bring the iPod's managed library in line with ``music_dir``.

    Only tracks carrying our marker are ever removed or updated; music added by
    other tools stays untouched. ``dry_run`` computes and prints the plan only.
    """
    report = Report()
    if not guid:
        from .device import discover_guid
        guid = discover_guid()
    db = pygpod.Database(mountpoint)
    sysinfo_guid = read_sysinfo_guid(mountpoint)
    if sysinfo_guid and sysinfo_guid != guid:
        raise RuntimeError(
            f"SysInfo says {sysinfo_guid} but the connected iPod is {guid}; "
            "refusing to sign a database for the wrong device"
        )
    dbpath = os.path.join(mountpoint, ITUNES_DB)
    with open(dbpath, "rb") as f:
        ensure_hash_info(mountpoint, guid, f.read())

    diff, _source = plan(db, music_dir, exts)
    if dry_run:
        return report, diff
    if not sysinfo_guid:
        write_sysinfo_guid(mountpoint, guid)

    existing = current_tracks(db)
    for info in diff.added:
        try:
            db.add_track(info.path, **info.kwargs())
            report.added.append(display_name(info))
        except Exception as exc:
            report.errors.append(f"add {info.key}: {exc}")
    for key in diff.removed:
        track = existing.get(key)
        if track is None:
            continue
        try:
            name = clean_title(track.title or "") or key
            db.remove_track(track, delete_file=True)
            report.removed.append(name)
        except Exception as exc:
            report.errors.append(f"remove {key}: {exc}")
    for info in diff.changed:
        track = existing.get(info.key)
        if track is None:
            continue
        try:
            update_track_metadata(track, info)
            report.updated.append(display_name(info))
        except Exception as exc:
            report.errors.append(f"update {info.key}: {exc}")

    if report.errors:
        return report
    if db.modified:
        db.save()
    report.signed = re_sign(dbpath, guid)
    report.apple_double_removed = clean_apple_double(mountpoint)
    return report
