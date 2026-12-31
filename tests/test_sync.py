"""Tests for the pure (no-iPod) parts of ipod-sync."""

from __future__ import annotations

import os

from ipod_sync.library import display_name, metadata, scan_library
from ipod_sync.model import MANAGED_MARKER
from ipod_sync.sync import clean_title, parse_managed


class FakeTrack:
    def __init__(self, **kw):
        for key, value in kw.items():
            setattr(self, key, value)


def test_marker_roundtrip():
    title = "Mojito" + MANAGED_MARKER + "周杰伦/Mojito - Single/Mojito.aiff"
    assert parse_managed(title) == "周杰伦/Mojito - Single/Mojito.aiff"
    assert clean_title(title) == "Mojito"
    assert parse_managed("Mojito") is None


def test_metadata_from_directory_layout(tmp_path):
    path = tmp_path / "Adele" / "25" / "Adele - All I Ask.aiff"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"FORM\x00\x00\x00\x04AIFF")
    info = metadata(str(path), "Adele/25/Adele - All I Ask.aiff")
    assert info.title == "All I Ask"
    assert info.artist == "Adele"
    assert info.album == "25"
    assert info.albumartist == "Adele"
    assert info.kwargs()["title"].endswith(MANAGED_MARKER + info.key)


def test_metadata_numbered_filename(tmp_path):
    path = tmp_path / "周杰伦" / "七里香" / "1-07 乱舞春秋.aiff"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not audio")
    info = metadata(str(path), "周杰伦/七里香/1-07 乱舞春秋.aiff")
    assert info.title == "乱舞春秋"
    assert info.cd_number == 1


def test_scan_library_stable_keys(tmp_path):
    for rel in ("Adele/25/a.aiff", "Adele/25/b.AIFF", "Adele/25/readme.md",
                "Beyond/Best/c.mp3", "Adele/25/.DS_Store"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    found = scan_library(str(tmp_path))
    assert sorted(found) == ["Adele/25/a.aiff", "Adele/25/b.AIFF", "Beyond/Best/c.mp3"]
    assert found["Adele/25/a.aiff"].artist == "Adele"
    assert display_name(found["Adele/25/a.aiff"]) == "Adele/25/a"


def test_plan_is_computed_from_managed_tracks():
    from ipod_sync.sync import metadata_fingerprint, plan
    from ipod_sync.model import TrackInfo

    class FakeDB:
        def __init__(self, tracks):
            self.tracks = tracks

    info = TrackInfo(path="/x", key="A/A/song.aiff", title="song", artist="A", album="A",
                     albumartist="A")
    track = FakeTrack(title="song" + MANAGED_MARKER + info.key, artist="A", album="A",
                      albumartist="A", genre="", composer="", year=0, track_number=0,
                      total_tracks=0, cd_number=0, total_cds=0)
    assert metadata_fingerprint(track, info)
    assert not metadata_fingerprint(FakeTrack(title=track.title, artist="Old", album="A",
                                              albumartist="A", genre="", composer="", year=0,
                                              track_number=0, total_tracks=0, cd_number=0,
                                              total_cds=0), info)
    assert parse_managed(FakeTrack(title="Someone else's song").title) is None


def test_device_guid_helpers(tmp_path):
    from ipod_sync.device import (DEVICE_DIR, read_sysinfo_guid,
                                  write_sysinfo_guid, usb_serial_from_spusbhost)

    root = tmp_path / "mnt" / DEVICE_DIR
    root.mkdir(parents=True)
    write_sysinfo_guid(str(tmp_path / "mnt"), "0A270015624FA0AB")
    assert read_sysinfo_guid(str(tmp_path / "mnt")) == "0A270015624FA0AB"
    content = (root / "SysInfo").read_text()
    assert "FirewireGuid: 0x0A270015624FA0AB" in content
    # no iPod connected in CI: helper returns None or a 16-hex serial, never raises
    value = usb_serial_from_spusbhost()
    assert value is None or (len(value) == 16 and all(c in "0123456789ABCDEF" for c in value))
