from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List
import time


def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def render_yolo_group(
    *,
    model,
    image_paths: List[str],
    out_root: Path,
    date: str,
    conf: float | None = None,
) -> Dict[str, Any]:
    """
    Run YOLO on a list of images and write annotated images to:
      runs/vision_renders/{date}_{ts}/
    Returns a manifest containing relative URLs under /runs/...
    """
    from PIL import Image  # Pillow is required

    ts = time.strftime("%Y%m%d_%H%M%S")
    out_dir = out_root / "vision_renders" / f"{date}_{ts}"
    _ensure_dir(out_dir)

    # Ultralytics returns one Result per image.
    results = model.predict(source=image_paths, verbose=False, conf=conf) if conf is not None else model.predict(source=image_paths, verbose=False)

    files = []
    per_image = []

    for idx, res in enumerate(results):
        # res.plot() returns annotated image array (usually BGR uint8).
        plotted = res.plot()
        img = Image.fromarray(plotted[..., ::-1])  # BGR->RGB
        name = Path(image_paths[idx]).name
        out_name = f"{idx:03d}_{name}"
        out_path = out_dir / out_name
        img.save(out_path, format="JPEG", quality=90)

        files.append(str(out_path))
        per_image.append(
            {
                "index": idx,
                "input_path": image_paths[idx],
                "output_file": str(out_path),
                "output_url": "/runs/" + str(out_path).replace("\\", "/").split("runs/")[-1],
            }
        )

    manifest = {
        "date": date,
        "num_images": len(image_paths),
        "out_dir": str(out_dir),
        "out_dir_url": "/runs/" + str(out_dir).replace("\\", "/").split("runs/")[-1],
        "per_image": per_image,
    }

    # write manifest
    import json

    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
