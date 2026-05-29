import os
from services.config import SAVE_DIR


def list_captures(limit: int = 20):
    if not os.path.exists(SAVE_DIR):
        return []
    files = sorted(
        [f for f in os.listdir(SAVE_DIR) if f.endswith(".jpg")],
        reverse=True,
    )
    return [f"/static/captures/{f}" for f in files[:limit]]
