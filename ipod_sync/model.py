"""Constants and small data structures shared by the sync engine and CLI."""

from __future__ import annotations

from dataclasses import dataclass, field

# Marker written into an mhod type 1 (title) string. The iPod ignores the
# trailing control characters, and iTunes/libgpod preserve unknown mhod text.
MANAGED_MARKER = "\x01ips:"

# Extensions pygpod can put on an iPod without ffmpeg conversion.
DEFAULT_AUDIO_EXTS = (".aiff", ".aif", ".mp3", ".m4a", ".m4b", ".aac", ".wav")

# AppleDouble sidecars macOS writes on FAT32 volumes.
APPLEDOUBLE_PREFIX = "._"


@dataclass
class TrackInfo:
    """A source file plus the metadata that will be written to the iPod."""

    path: str
    key: str
    title: str = ""
    artist: str = ""
    album: str = ""
    albumartist: str = ""
    genre: str = ""
    composer: str = ""
    year: int = 0
    track_number: int = 0
    total_tracks: int = 0
    cd_number: int = 0
    total_cds: int = 0

    def kwargs(self) -> dict:
        """Keyword arguments for ``pygpod.Database.add_track``."""
        out = {"title": self.title + MANAGED_MARKER + self.key}
        for name in (
            "artist", "album", "albumartist", "genre", "composer", "year",
            "track_number", "total_tracks", "cd_number", "total_cds",
        ):
            value = getattr(self, name)
            if value:
                out[name] = value
        return out


@dataclass
class Plan:
    """The difference between a source library and an iPod's current library."""

    added: list[TrackInfo] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)  # managed keys (source ids)
    changed: list[TrackInfo] = field(default_factory=list)  # metadata updates
    unchanged: int = 0

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def summary(self) -> str:
        return (
            f"{len(self.added)} to add, {len(self.removed)} to remove, "
            f"{len(self.changed)} to update, {self.unchanged} unchanged"
        )


@dataclass
class Report:
    """What a sync actually did."""

    added: list[str] = field(default_factory=list)  # "artist/album/title"
    removed: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    signed: bool = False
    apple_double_removed: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors
