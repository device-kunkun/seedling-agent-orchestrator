from __future__ import annotations

from typing import Any, Dict, Optional
import io
import os
import threading
import time


_MODEL_LOCK = threading.Lock()
_CACHED_MODEL: Any | None = None
_CACHED_MODEL_PATH: str | None = None


def _get_model_path() -> str:
    # Default: project root/best0501.pt
    return os.environ.get("VISION_MODEL_PATH", "models/seedling-detector.pt")


def _lazy_load_ultralytics_model(model_path: str):
    global _CACHED_MODEL, _CACHED_MODEL_PATH

    with _MODEL_LOCK:
        if _CACHED_MODEL is not None and _CACHED_MODEL_PATH == model_path:
            return _CACHED_MODEL

        try:
            from ultralytics import YOLO  # type: ignore
        except Exception as e:  # pragma: no cover
            raise RuntimeError(f"ultralytics import failed: {e}") from e

        t0 = time.time()
        model = YOLO(model_path)
        _CACHED_MODEL = model
        _CACHED_MODEL_PATH = model_path
        _ = t0  # keep for future timing/debug
        return model


def _open_image_from_bytes(image_bytes: bytes):
    try:
        from PIL import Image  # type: ignore
    except Exception as e:  # pragma: no cover
        raise RuntimeError(f"Pillow import failed: {e}") from e
    return Image.open(io.BytesIO(image_bytes)).convert("RGB")


def _bgr_to_hsv(bgr):
    import cv2  # type: ignore

    return cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)


def _laplacian_var(gray):
    import cv2  # type: ignore

    lap = cv2.Laplacian(gray, cv2.CV_64F)
    return float(lap.var())


def _compute_roi_features(bgr_roi) -> Dict[str, Any]:
    """
    Compute lightweight, explainable features within tray ROI.
    Features are designed to work even for early stage (no green).
    """
    import numpy as np  # type: ignore
    import cv2  # type: ignore

    h, w = bgr_roi.shape[:2]
    if h < 10 or w < 10:
        return {"ok": False, "reason": "roi_too_small"}

    gray = cv2.cvtColor(bgr_roi, cv2.COLOR_BGR2GRAY)
    # Soil darkness proxy (0..1): ratio of very dark pixels.
    soil_dark_ratio = float((gray < 60).mean())
    # Texture proxy: Laplacian variance (bigger => more edges/texture).
    texture_score = _laplacian_var(gray)

    hsv = _bgr_to_hsv(bgr_roi)
    # Green mask (HSV heuristic). These thresholds are adjustable.
    # H: 35..85 (rough green), S/V > 40 to avoid gray/black noise.
    lower = np.array([35, 40, 40], dtype=np.uint8)
    upper = np.array([85, 255, 255], dtype=np.uint8)
    green_mask = cv2.inRange(hsv, lower, upper) > 0
    green_ratio = float(green_mask.mean())

    # Uniformity: split into grid and compute std of green ratios.
    grid = 6
    cell_rs = []
    for gy in range(grid):
        y0 = int(gy * h / grid)
        y1 = int((gy + 1) * h / grid)
        for gx in range(grid):
            x0 = int(gx * w / grid)
            x1 = int((gx + 1) * w / grid)
            m = green_mask[y0:y1, x0:x1]
            if m.size == 0:
                continue
            cell_rs.append(float(m.mean()))
    green_uniformity = float(np.std(cell_rs)) if cell_rs else 0.0

    # Gap ratio: fraction of grid cells with very low green coverage.
    gap_ratio = 0.0
    if cell_rs:
        gap_ratio = float(sum(1 for r in cell_rs if r < 0.01) / len(cell_rs))

    return {
        "ok": True,
        "soil_dark_ratio": soil_dark_ratio,
        "texture_score": texture_score,
        "green_ratio": green_ratio,
        "green_uniformity": green_uniformity,
        "gap_ratio": gap_ratio,
    }


def _leaf_stage_from_green_ratio(green_ratio: float) -> str:
    """
    Map green coverage to rice seedling leaf-stage style labels.
    Thresholds are heuristic and should be calibrated with labeled data.
    """
    if green_ratio < 0.015:
        return "立针"
    if green_ratio < 0.03:
        return "一叶"
    if green_ratio < 0.06:
        return "一叶一心"
    if green_ratio < 0.10:
        return "二叶"
    if green_ratio < 0.16:
        return "二叶一心"
    if green_ratio < 0.24:
        return "三叶"
    return "三叶一心"


def _rule_stage_from_leaf_stage(leaf_stage: str) -> str:
    mapping = {
        "立针": "第一完全叶伸长期",
        "一叶": "第一完全叶伸长期",
        "一叶一心": "第一完全叶伸长期",
        "二叶": "离乳期",
        "二叶一心": "离乳期",
        "三叶": "离乳期",
        "三叶一心": "移栽期",
    }
    return mapping.get(leaf_stage, "第一完全叶伸长期")


def _manual_profile_from_leaf_stage(leaf_stage: str) -> Dict[str, Any]:
    """
    Attach handbook-aligned nursery period metadata to current vision stage.
    This keeps raw image features and agronomic reference data together.
    """
    profiles: Dict[str, Dict[str, Any]] = {
        "立针": {
            "key_period_name": "种子根发育期",
            "day_range": [1, 9],
            "leaf_age_range": [0.5, 1.5],
            "standard_temp_c_range": [25.0, 28.0],
            "duration_day_range": [7, 9],
            "management_focus": "床温不超过32℃，超温时打开大棚两头通风",
            "phenotype_reference": {
                "leaf_age": 0.5,
                "height_mm": 25.4,
                "stem_base_width_mm": 1.45,
                "internode_mm": None,
                "heart_leaf_length_mm": None,
                "leaf_temp_c": 25.6,
                "env_reference": {
                    "temp_max_c": 31.5,
                    "temp_min_c": 15.9,
                    "temp_avg_c": 21.3,
                    "effective_temp_sum": 11.3,
                    "humidity_max_pct": 86.1,
                    "humidity_min_pct": 19.0,
                    "humidity_avg_pct": 43.8,
                },
            },
        },
        "一叶": {
            "key_period_name": "种子根发育期",
            "day_range": [1, 9],
            "leaf_age_range": [0.5, 1.5],
            "standard_temp_c_range": [25.0, 28.0],
            "duration_day_range": [7, 9],
            "management_focus": "床温不超过32℃，超温时打开大棚两头通风",
            "phenotype_reference": None,
        },
        "一叶一心": {
            "key_period_name": "第一完全叶伸长期",
            "day_range": [10, 11],
            "leaf_age_range": [2.0, 2.5],
            "standard_temp_c_range": [22.0, 25.0],
            "duration_day_range": [5, 7],
            "management_focus": "床温控制22~25℃，最高不超过28℃",
            "phenotype_reference": {
                "leaf_age": None,
                "height_mm": 25.5,
                "stem_base_width_mm": 1.89,
                "internode_mm": 29.0,
                "heart_leaf_length_mm": 27.0,
                "leaf_temp_c": None,
                "env_reference": {
                    "temp_max_c": 30.8,
                    "temp_min_c": 18.0,
                    "temp_avg_c": 21.9,
                    "effective_temp_sum": 11.9,
                    "humidity_max_pct": 100.0,
                    "humidity_min_pct": 60.1,
                    "humidity_avg_pct": 94.9,
                },
                "source_note": "部分数值由手册整理录入，建议后续按原始台账复核。",
            },
        },
        "二叶": {
            "key_period_name": "离乳期",
            "day_range": [12, 19],
            "leaf_age_range": [2.5, 3.0],
            "standard_temp_c_range": [20.0, 22.0],
            "duration_day_range": [10, 14],
            "management_focus": "床温20~22℃，最高不超过25℃（双二五标准）",
            "phenotype_reference": None,
        },
        "二叶一心": {
            "key_period_name": "离乳期",
            "day_range": [12, 19],
            "leaf_age_range": [2.5, 3.0],
            "standard_temp_c_range": [20.0, 22.0],
            "duration_day_range": [10, 14],
            "management_focus": "床温20~22℃，最高不超过25℃（双二五标准）",
            "phenotype_reference": None,
        },
        "三叶": {
            "key_period_name": "离乳期",
            "day_range": [12, 19],
            "leaf_age_range": [2.5, 3.0],
            "standard_temp_c_range": [20.0, 22.0],
            "duration_day_range": [10, 14],
            "management_focus": "床温20~22℃，最高不超过25℃（双二五标准）",
            "phenotype_reference": None,
        },
        "三叶一心": {
            "key_period_name": "移栽前准备期",
            "day_range": [20, 21],
            "leaf_age_range": [3.1, 3.5],
            "standard_temp_c_range": [18.0, 22.0],
            "duration_day_range": [2, 3],
            "management_focus": "大通风，夜间温度>10℃时昼夜通风",
            "phenotype_reference": None,
        },
    }
    out = dict(profiles.get(leaf_stage, profiles["一叶一心"]))
    out["rule_stage"] = _rule_stage_from_leaf_stage(leaf_stage)
    return out


def _summarize_ultralytics_result(res) -> Dict[str, Any]:
    """
    Convert Ultralytics Results (single image) into a compact, JSON-friendly dict.
    We keep summary + up to 50 boxes to avoid huge payloads.
    """
    names = getattr(res, "names", None) or {}
    boxes = getattr(res, "boxes", None)
    if boxes is None:
        return {"num_detections": 0, "classes_top": [], "boxes": []}

    cls = getattr(boxes, "cls", None)
    conf = getattr(boxes, "conf", None)
    xyxy = getattr(boxes, "xyxy", None)

    # Convert tensors to Python lists defensively
    def to_list(x):
        if x is None:
            return []
        try:
            return x.detach().cpu().tolist()
        except Exception:
            try:
                return x.cpu().tolist()
            except Exception:
                try:
                    return x.tolist()
                except Exception:
                    return []

    cls_list = to_list(cls)
    conf_list = to_list(conf)
    xyxy_list = to_list(xyxy)

    n = min(len(cls_list), len(conf_list), len(xyxy_list))
    n_keep = min(n, 50)

    # class counts
    counts: Dict[str, int] = {}
    boxes_out = []
    for i in range(n_keep):
        c = int(cls_list[i])
        label = names.get(c, str(c))
        counts[label] = counts.get(label, 0) + 1
        x1, y1, x2, y2 = xyxy_list[i]
        boxes_out.append(
            {
                "cls": c,
                "label": label,
                "conf": float(conf_list[i]),
                "xyxy": [float(x1), float(y1), float(x2), float(y2)],
            }
        )

    classes_top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    return {
        "num_detections": n,
        "classes_top": [{"label": k, "count": v} for k, v in classes_top],
        "boxes": boxes_out,
    }


def predict_vision(
    state: Dict[str, Any],
    *,
    image_bytes: Optional[bytes] = None,
    image_path: Optional[str] = None,
    image_paths: Optional[list[str]] = None,
) -> Dict[str, Any]:
    """
    Vision model (YOLO) inference.
    - If no image is provided, returns a placeholder payload (compat with MVP).
    - If dependencies are missing or inference fails, returns vision_enabled=False with error details.
    """

    if image_bytes is None and not image_path and not image_paths:
        return {"vision_enabled": False, "vision_note": "placeholder - no image provided"}

    model_path = _get_model_path()
    try:
        model = _lazy_load_ultralytics_model(model_path)
        if image_paths:
            results = model.predict(source=image_paths, verbose=False)
            per_image = []
            agg_counts: Dict[str, int] = {}
            total_det = 0
            roi_features_all = []
            for idx, res in enumerate(results):
                s = _summarize_ultralytics_result(res)
                per_image.append({"index": idx, "path": image_paths[idx], "summary": s})
                total_det += int(s.get("num_detections", 0) or 0)
                for it in s.get("classes_top", []) or []:
                    label = it.get("label")
                    count = int(it.get("count", 0) or 0)
                    if label:
                        agg_counts[label] = agg_counts.get(label, 0) + count

                # ROI post-processing: compute features inside tray boxes
                # Note: res.orig_img is typically BGR ndarray.
                bgr = getattr(res, "orig_img", None)
                if bgr is not None:
                    for b in s.get("boxes", []):
                        if b.get("label") != "tray":
                            continue
                        x1, y1, x2, y2 = b.get("xyxy", [0, 0, 0, 0])
                        x1i, y1i, x2i, y2i = int(max(0, x1)), int(max(0, y1)), int(x2), int(y2)
                        roi = bgr[y1i:y2i, x1i:x2i]
                        feats = _compute_roi_features(roi)
                        if feats.get("ok"):
                            roi_features_all.append(feats)

            # Aggregate ROI features across images
            vision_features = {"enabled": False}
            if roi_features_all:
                import numpy as np  # type: ignore

                def agg(key: str):
                    vals = [float(x.get(key, 0.0)) for x in roi_features_all if x.get("ok")]
                    if not vals:
                        return None
                    return {
                        "mean": float(np.mean(vals)),
                        "median": float(np.median(vals)),
                        "min": float(np.min(vals)),
                        "max": float(np.max(vals)),
                    }

                green = agg("green_ratio")
                leaf_stage = _leaf_stage_from_green_ratio(float(green["median"]) if green else 0.0)
                rule_stage = _rule_stage_from_leaf_stage(leaf_stage)
                manual_profile = _manual_profile_from_leaf_stage(leaf_stage)
                vision_features = {
                    "enabled": True,
                    "roi_count": len(roi_features_all),
                    "stage": leaf_stage,
                    "stage_cn": leaf_stage,
                    "leaf_stage": leaf_stage,
                    "rule_stage": rule_stage,
                    "key_period_name": manual_profile.get("key_period_name"),
                    "day_range": manual_profile.get("day_range"),
                    "leaf_age_range": manual_profile.get("leaf_age_range"),
                    "standard_temp_c_range": manual_profile.get("standard_temp_c_range"),
                    "duration_day_range": manual_profile.get("duration_day_range"),
                    "management_focus": manual_profile.get("management_focus"),
                    "phenotype_reference": manual_profile.get("phenotype_reference"),
                    "soil_dark_ratio": agg("soil_dark_ratio"),
                    "texture_score": agg("texture_score"),
                    "green_ratio": green,
                    "green_uniformity": agg("green_uniformity"),
                    "gap_ratio": agg("gap_ratio"),
                }

            classes_top = sorted(agg_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
            return {
                "vision_enabled": True,
                "vision_model_path": model_path,
                "input": {"image_paths": image_paths, "num_images": len(image_paths)},
                "summary": {
                    "num_images": len(image_paths),
                    "total_detections": total_det,
                    "classes_top": [{"label": k, "count": v} for k, v in classes_top],
                },
                "vision_features": vision_features,
                "per_image": per_image,
            }
        if image_bytes is not None:
            img = _open_image_from_bytes(image_bytes)
            results = model.predict(source=img, verbose=False)
        else:
            results = model.predict(source=image_path, verbose=False)

        res0 = results[0] if results else None
        summary = _summarize_ultralytics_result(res0) if res0 is not None else {"num_detections": 0}
        return {
            "vision_enabled": True,
            "vision_model_path": model_path,
            "input": {"image_path": image_path, "image_bytes_len": len(image_bytes) if image_bytes else None},
            "summary": summary,
        }
    except Exception as e:
        return {
            "vision_enabled": False,
            "vision_note": "vision inference failed",
            "vision_error": str(e),
            "vision_model_path": model_path,
        }
