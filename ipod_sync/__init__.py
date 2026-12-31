"""ipod-sync: idempotent local-music sync for disk-mode iPods."""

from .model import Plan, Report, TrackInfo
from .sync import plan, sync

__version__ = "0.1.0"
__all__ = ["Plan", "Report", "TrackInfo", "plan", "sync", "__version__"]
