from typing import Dict, Any
from pathlib import Path
import json
import time


def append_jsonl(path: str, obj: Dict[str, Any]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    obj = dict(obj)
    obj["_ts"] = time.time()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
