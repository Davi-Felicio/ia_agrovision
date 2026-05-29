import os
import cv2
import time
import uuid
import threading
from datetime import datetime
from collections import defaultdict

from ultralytics import YOLO
from services import config
from services.event_repository import save_event

_last_frame = None
_last_frame_lock = threading.Lock()
_camera_online = False
_camera_connected = False
_source_type = "local"

_detection_state = defaultdict(int)
_last_alert_time = defaultdict(lambda: 0.0)

_model = None
_model_lock = threading.Lock()


def _get_model():
    global _model
    with _model_lock:
        if _model is None:
            _model = YOLO(config.MODEL_PATH)
    return _model


def get_last_frame():
    with _last_frame_lock:
        return _last_frame.copy() if _last_frame is not None else None


def has_frame() -> bool:
    with _last_frame_lock:
        return _last_frame is not None


def get_status() -> dict:
    return {
        "online": _camera_online,
        "connected": _camera_connected,
        "has_live_frame": has_frame(),
        "source_type": _source_type,
        "source": str(config.CAMERA_SOURCE),
    }


def reset_detection():
    _detection_state.clear()
    _last_alert_time.clear()


def _detect_source_type(source) -> str:
    if isinstance(source, int):
        return "local"
    src = str(source).lower()
    if src.startswith("rtsp://") or src.startswith("http://") or src.startswith("https://"):
        return "stream"
    return "file"


def _draw_box(frame, x1, y1, x2, y2, label, conf):
    text = f"{label} {conf:.2f}"
    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
    cv2.putText(frame, text, (x1, max(20, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)


def _should_alert(label: str) -> bool:
    return (time.time() - _last_alert_time[label]) > config.ALERT_COOLDOWN_SECONDS


def process_stream():
    global _last_frame, _camera_online, _camera_connected, _source_type

    os.makedirs(config.SAVE_DIR, exist_ok=True)
    model = _get_model()
    _source_type = _detect_source_type(config.CAMERA_SOURCE)
    _camera_online = True

    while True:
        cap = cv2.VideoCapture(config.CAMERA_SOURCE)

        if not cap.isOpened():
            print(f"[CAMERA] Não foi possível abrir: {config.CAMERA_SOURCE}. Tentando em {config.CAMERA_RECONNECT_SECONDS}s...")
            _camera_connected = False
            time.sleep(config.CAMERA_RECONNECT_SECONDS)
            continue

        _camera_connected = True
        print(f"[CAMERA] Conectada. Fonte: {config.CAMERA_SOURCE} ({_source_type})")

        while True:
            ok, frame = cap.read()
            if not ok:
                print("[CAMERA] Frame inválido. Reconectando...")
                _camera_connected = False
                break

            results = model(frame, conf=config.CONFIDENCE_THRESHOLD, verbose=False)

            found_labels: set = set()
            best_conf: dict = {}

            for result in results:
                if result.boxes is None:
                    continue
                for box in result.boxes:
                    cls_id = int(box.cls[0].item())
                    conf = float(box.conf[0].item())
                    label = model.names[cls_id]

                    if label not in config.TARGET_CLASSES:
                        continue

                    found_labels.add(label)
                    if label not in best_conf or conf > best_conf[label]:
                        best_conf[label] = conf

                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    _draw_box(frame, x1, y1, x2, y2, label, conf)

            for label in config.TARGET_CLASSES:
                _detection_state[label] = _detection_state[label] + 1 if label in found_labels else 0

            for label in found_labels:
                if _detection_state[label] >= config.MIN_CONSECUTIVE_FRAMES and _should_alert(label):
                    event_id = str(uuid.uuid4())[:8]
                    filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{label}_{event_id}.jpg"
                    filepath = os.path.join(config.SAVE_DIR, filename)
                    cv2.imwrite(filepath, frame)
                    confidence = best_conf.get(label, 0.0)
                    save_event(event_id, label, confidence, f"/static/captures/{filename}")
                    _last_alert_time[label] = time.time()
                    print(f"[ALERTA] {label} | conf={confidence:.2f} | salvo em {filepath}")

            with _last_frame_lock:
                _last_frame = frame.copy()

            time.sleep(0.05)

        cap.release()
        time.sleep(config.CAMERA_RECONNECT_SECONDS)


def generate_mjpeg():
    while True:
        frame = get_last_frame()
        if frame is None:
            time.sleep(0.1)
            continue
        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            continue
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n"
            + buffer.tobytes()
            + b"\r\n"
        )
        time.sleep(0.05)
