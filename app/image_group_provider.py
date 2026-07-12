from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import re
from typing import Dict, List, Optional


_DATE_RE = re.compile(r"^(?P<date>\d{4}-\d{2}-\d{2})-")


def get_default_image_root() -> Path:
    """
    Default to the dataset folder in repo root.
    Override with env VISION_IMAGE_ROOT if needed.
    """
    return Path(os.environ.get("VISION_IMAGE_ROOT", "sample_data/images"))


def _is_image(path: Path) -> bool:
    return path.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _extract_date(name: str) -> Optional[str]:
    m = _DATE_RE.match(name)
    return m.group("date") if m else None


def list_image_groups(root: Path) -> List[Dict]:
    """
    Group images by YYYY-MM-DD prefix in filename.
    Returns sorted by date ascending.
    """
    if not root.exists():
        return []

    groups: Dict[str, List[str]] = {}
    for p in root.iterdir():
        if not p.is_file() or not _is_image(p):
            continue
        date = _extract_date(p.name)
        if not date:
            continue
        groups.setdefault(date, []).append(str(p))

    out = []
    for date, files in groups.items():
        files_sorted = sorted(files)
        out.append(
            {
                "date": date,
                "count": len(files_sorted),
                "example_files": files_sorted[:5],
            }
        )
    out.sort(key=lambda x: x["date"])
    return out


def pick_group_files(root: Path, date: Optional[str] = None, limit: Optional[int] = None) -> List[str]:
    groups = list_image_groups(root)
    if not groups:
        return []
    chosen = None
    if date:
        for g in groups:
            if g["date"] == date:
                chosen = g
                break
    if chosen is None:
        chosen = groups[0]  # default: first group

    # Re-scan for full list (not just examples)
    files: List[str] = []
    for p in root.iterdir():
        if not p.is_file() or not _is_image(p):
            continue
        d = _extract_date(p.name)
        if d == chosen["date"]:
            files.append(str(p))
    files.sort()
    if limit is not None:
        files = files[: max(0, int(limit))]
    return files
