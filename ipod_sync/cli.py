"""Command line interface for ipod-sync."""

from __future__ import annotations

import argparse
import os
import platform
import sys

from .library import display_name
from .model import DEFAULT_AUDIO_EXTS


def default_music_dir() -> str:
    return os.path.expanduser("~/Music")


def default_mountpoint() -> str:
    if platform.system() == "Darwin":
        volumes = "/Volumes"
        try:
            for name in os.listdir(volumes):
                candidate = os.path.join(volumes, name)
                if os.path.isdir(os.path.join(candidate, "iPod_Control", "iTunes")):
                    return candidate
        except OSError:
            pass
        return os.path.join(volumes, "IPOD")
    return os.path.expanduser("~/mnt/ipod")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ipod-sync",
        description="Sync local music to a disk-mode iPod Classic without Apple Music or iTunes",
    )
    parser.add_argument("--music-dir", default=default_music_dir(),
                        help="local library root (default: %(default)s)")
    parser.add_argument("--mountpoint", default=default_mountpoint(),
                        help="iPod volume (default: autodetect, else %(default)s)")
    parser.add_argument("--guid", default=None,
                        help="FirewireGuid; autodetected over USB when omitted")
    parser.add_argument("--ext", action="append", default=None,
                        help=f"audio extension to include (default: {', '.join(DEFAULT_AUDIO_EXTS)})")
    parser.add_argument("--dry-run", action="store_true",
                        help="show what would change, write nothing")
    parser.add_argument("--verify", action="store_true",
                        help="read-only check of the database, signatures and media files")
    return parser


def print_plan(diff) -> None:
    print(diff.summary())
    for info in diff.added:
        print(f"  + {display_name(info)}  [{info.key}]")
    for key in diff.removed:
        print(f"  - {key}")
    for info in diff.changed:
        print(f"  ~ {display_name(info)}  [{info.key}]")


def verify(args) -> int:
    import pygpod
    from pygpod.hash.checksum import detect_checksum_type
    from pygpod.hash.hash58 import compute_hash58
    from pygpod.hash.hash72 import compute_hash72, extract_hash72_params
    from .device import ITUNES_DB, read_sysinfo_guid
    from .sync import current_tracks

    dbpath = os.path.join(args.mountpoint, ITUNES_DB)
    with open(dbpath, "rb") as f:
        data = f.read()
    guid = args.guid or read_sysinfo_guid(args.mountpoint)
    print("signature:", detect_checksum_type(data) or "none")
    params = extract_hash72_params(data)
    print("hash72 valid:", compute_hash72(data, iv=params[0], random_bytes=params[1]) == data
          if params else False)
    print("hash58 valid:", compute_hash58(data, guid) == data if guid else "no GUID")
    db = pygpod.Database(args.mountpoint)
    missing = []
    for track in db.tracks:
        rel = track.ipod_path.lstrip(":").replace(":", os.sep)
        if not os.path.isfile(os.path.join(args.mountpoint, rel)):
            missing.append(track.ipod_path)
    print("tracks:", len(db.tracks), "managed:", len(current_tracks(db)))
    print("missing media:", len(missing))
    print("with artwork:", sum(1 for t in db.tracks if t.has_artwork))
    report = db.check()
    print("doctor:", report.summary())
    for issue in report.issues:
        if issue.kind != "model_unidentified":
            print(f"  {issue.kind}: {issue.subject}: {issue.message}")
    return 0 if not missing and not report.by_kind("checksum_mismatch") else 1


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.verify:
        return verify(args)
    if not os.path.isdir(args.music_dir):
        print(f"music directory not found: {args.music_dir}", file=sys.stderr)
        return 2
    if not os.path.isdir(os.path.join(args.mountpoint, "iPod_Control", "iTunes")):
        print(f"not a disk-mode iPod: {args.mountpoint}", file=sys.stderr)
        return 2

    from .sync import sync
    try:
        result = sync(args.mountpoint, args.music_dir, guid=args.guid,
                      dry_run=args.dry_run, exts=tuple(args.ext) if args.ext else ())
    except (RuntimeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        report, diff = result
        print_plan(diff)
        return 0
    print(f"added {len(result.added)}, removed {len(result.removed)}, "
          f"updated {len(result.updated)}, re-signed={result.signed}, "
          f"sidecars removed={result.apple_double_removed}")
    for name in result.added[:20]:
        print(f"  + {name}")
    for name in result.removed[:20]:
        print(f"  - {name}")
    for name in result.updated[:20]:
        print(f"  ~ {name}")
    if len(result.added) > 20 or len(result.removed) > 20 or len(result.updated) > 20:
        print("  ... (first 20 of each shown)")
    for error in result.errors:
        print(f"ERROR {error}", file=sys.stderr)
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
