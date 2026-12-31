# ipod-sync

Sync a local music library to a **disk-mode iPod** (iPod Classic, iPod Video,
nano 1G–4G, mini …) without Apple Music, an Apple Music subscription, iTunes,
Finder sync, or iCloud Music Library.

It works because classic iPods mount as a plain FAT32 disk and read their
library from `iPod_Control/iTunes/iTunesDB`. This tool writes that database with
[pygpod](https://github.com/Bionded/pygpod), copies the audio into
`iPod_Control/Music/Fxx`, and re-signs the database. No DRM is involved: these
are your own files on your own device.

## Features

- **Idempotent / incremental**: run it again any time. It diffs the source
  library against the iPod and only adds new songs, removes songs that
  disappeared, and updates changed metadata. Re-running with no changes does
  nothing to the database.
- **Reports the diff**: `--dry-run` prints `+ added`, `- removed`, `~ updated`;
  a real run prints the same change list plus signature/sidecar cleanup.
- **Only manages its own tracks**: tracks added by other tools (no identity
  marker) are never deleted or overwritten.
- **No hardcoded device identity**: the FirewireGuid is discovered over USB
  (`system_profiler` / `ioreg` on macOS), mount point is autodetected, and the
  hash72 IV is extracted from the iPod's own signed database into `HashInfo`.
- **Correct signatures**: refreshes both `hash58` (FirewireGuid HMAC) and
  `hash72` (device IV) that Classic firmware checks, and verifies them with
  `--verify`.
- Metadata from ID3/MP4 tags, filled in from an `artist/album/song` layout;
  embedded cover art becomes iPod thumbnails.
- Removes the `._*` AppleDouble sidecars macOS leaves on FAT32 volumes.

## Requirements

- Python 3.9+
- macOS, Linux or Windows (USB GUID autodetection is macOS-first; `--guid`
  works everywhere)
- An iPod that mounts as USB mass storage and already has an
  `iPod_Control/iTunes/iTunesDB` created by iTunes/Finder once. **iPod touch,
  iPhone and iPad are not supported** — they do not expose the database as
  files.
- AIFF/WAV/MP3/M4A/AAC files. Anything else needs conversion to a supported
  format before syncing (ffmpeg is intentionally not a dependency).

## Install

```bash
pip install .
# or, from a checkout:
python3 -m pip install -e .
```

## Usage

```bash
# see what would change (read only)
ipod-sync --music-dir "/path/to/Music" --dry-run

# sync
ipod-sync --music-dir "/path/to/Music"

# explicit paths / GUID when autodetection is not possible
ipod-sync --mountpoint /Volumes/IPOD --guid YOUR_DEVICE_GUID \
          --music-dir "$HOME/Library/Mobile Documents/com~apple~CloudDocs/Music"

# verify signatures, media files, artwork and doctor report
ipod-sync --verify
```

On macOS the default `--music-dir` is `~/Music` and the mountpoint is found by
scanning `/Volumes` for a volume with `iPod_Control/iTunes`. `--guid` can be
found with `system_profiler SPUSBHostDataType -json` (the 16-hex
`USBDeviceKeySerialNumber` of the iPod).

### What a run prints

```
2 to add, 1 to remove, 0 to update, 322 unchanged
  + Adele/30/New Song  [Adele/30/New Song.aiff]
  - Beyond/Old/Old Song.aiff
```

A real run ends with the applied change list. `--dry-run` never writes.

## How identity and deduplication work

Each managed track's title carries a hidden marker (`\x01ips:` + the file path
relative to the music directory), stored in the iTunesDB title mhod. The iPod
ignores the trailing control bytes. Sync keys off that stable relative path, so:

- renaming a file = remove + add,
- moving the whole library to another folder/machine = unchanged,
- adding a song = add only that song,
- deleting a song = remove only that track (and its audio file),
- editing tags = in-place metadata update, no re-copy of audio.

Tracks without the marker are left alone. The first sync on an iPod whose
library came from another tool will therefore add this library's songs without
deleting anything existing.

## Signatures

Classic-era iPods only accept a correctly signed iTunesDB. Two independent
signatures can be present:

| offset | scheme | key |
| --- | --- | --- |
| `0x58` (20 bytes) | hash58 | HMAC-SHA1 derived from FirewireGuid |
| `0x72` (46 bytes) | hash72 | AES signature with a device-specific IV/random part |

`pygpod` handles hash72 but leaves the old hash58 when the model is
unidentified, so `ipod-sync` recomputes both after every save. The GUID is
written to `iPod_Control/Device/SysInfo` and the hash72 IV/random part to
`iPod_Control/Device/HashInfo`, both standard libgpod locations.

## Backup first

```bash
mkdir -p ipod-backup
cp -p /Volumes/IPOD/iPod_Control/iTunes/iTunesDB \
      /Volumes/IPOD/iPod_Control/Artwork/ArtworkDB ipod-backup/
```

`--dry-run` and `--verify` are read-only. A real sync writes to the iPod, so
keep a backup of the original database before the first run.

## Development

```bash
python3 -m pip install -e ".[dev]"
python3 -m pytest
```

## License

MIT — see [LICENSE](LICENSE). Built on `pygpod` (LGPL-2.1-or-later),
`mutagen` and `Pillow`; check their licenses when redistributing.
