"""Read a local music library and turn it into stable, syncable metadata."""

from __future__ import annotations

import glob
import os
import re

from mutagen import File as MutagenFile

from .model import DEFAULT_AUDIO_EXTS, TrackInfo


def scan_library(music_dir: str, exts=DEFAULT_AUDIO_EXTS) -> dict[str, TrackInfo]:
    """Return {stable key: TrackInfo} for every audio file under ``music_dir``.

    The key is the path relative to ``music_dir`` (POSIX separators). Renaming a
    file shows up as remove + add; moving the library to another machine does not.
    """
    exts = tuple(e.lower() for e in exts)
    found: dict[str, TrackInfo] = {}
    for root, _dirs, files in os.walk(music_dir):
        for name in files:
            if os.path.splitext(name)[1].lower() not in exts:
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, music_dir).replace(os.sep, "/")
            found[rel] = metadata(path, rel, music_dir)
    return found


def glob_library(music_dir: str, exts=DEFAULT_AUDIO_EXTS):
    """Sorted source paths (used by the CLI for progress output)."""
    out = []
    for ext in exts:
        out.extend(glob.glob(os.path.join(music_dir, "**", "*" + ext), recursive=True))
        out.extend(glob.glob(os.path.join(music_dir, "**", "*" + ext.upper()), recursive=True))
    return sorted(set(out))


def metadata(path: str, key: str, music_dir: str = "") -> TrackInfo:
    """Metadata from ID3/MP4 tags, filled in from the artist/album/song layout."""
    parts = key.split("/")
    artist = parts[-3] if len(parts) >= 3 else ""
    album = parts[-2] if len(parts) >= 2 else ""
    name = os.path.splitext(parts[-1])[0]
    title = name
    prefix = artist + " - "
    if artist and title.startswith(prefix):
        title = title[len(prefix):]
    numbered = re.match(r"^(\d+)-(\d+)\s+(.*)$", title)
    if numbered:
        title = numbered.group(3)

    info = TrackInfo(path=path, key=key, title=title, artist=artist, album=album,
                     albumartist=artist)
    if numbered:
        info.cd_number = int(numbered.group(1))
    try:
        audio = MutagenFile(path)
    except Exception:
        return info
    tags = getattr(audio, "tags", None) or {}

    def frame(*keys):
        for k in keys:
            v = tags.get(k)
            if v is not None:
                try:
                    return str(v.text[0])
                except (AttributeError, IndexError, TypeError):
                    return str(v)
        return ""

    for keys, field in (
        (("TIT2", "\xa9nam"), "title"),
        (("TPE1", "\xa9ART"), "artist"),
        (("TALB", "\xa9alb"), "album"),
        (("TPE2", "aART"), "albumartist"),
        (("TCON", "\xa9gen"), "genre"),
        (("TCOM", "\xa9wrt"), "composer"),
    ):
        value = frame(*keys)
        if value:
            setattr(info, field, value)
    year = frame("TDRC", "\xa9day")[:4]
    if year.isdigit():
        info.year = int(year)
    number = frame("TRCK", "trkn")
    first = re.split(r"[/,]", str(number))[0]
    if first.isdigit():
        info.track_number = int(first)
    total = re.split(r"[/,]", str(number))
    if len(total) > 1 and total[1].strip().isdigit():
        info.total_tracks = int(total[1].strip())
    disc = frame("TPOS", "disk")
    disc_first = re.split(r"[/,]", str(disc))[0]
    if disc_first.isdigit():
        info.cd_number = int(disc_first)
    return info


def display_name(info: TrackInfo) -> str:
    return f"{info.artist}/{info.album}/{info.title}" if info.artist else info.key
