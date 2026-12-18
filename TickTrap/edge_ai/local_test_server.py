"""
TickTrap Edge AI - Yerel Komuta Merkezi, 3B Dijital İkiz ve Hassas Algılama Sunucusu

Çalıştırma:
  python -u TickTrap/edge_ai/local_test_server.py
Tarayıcı:
  http://127.0.0.1:8090
"""

import base64
import io
import json
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image

from detector_engine import GATE_CLOSING_MS, GATE_HOLD_MS, GATE_OPENING_MS, TickDetectorEngine
from usb_camera_bridge import Esp32UsbCamera

try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
MODELS_DIR = BASE_DIR / "models"
STATIC_DIR = BASE_DIR / "static"
CAPTURES_DIR = BASE_DIR / "captures"
REPORT_PATH = MODELS_DIR / "evaluation_report.json"


class OptionalMqttBridge:
    """
    Mosquitto çalışıyorsa kararları ve DÜZELTİLMİŞ ayırıcı kapı (diverter) durumlarını yayınlar:
      - KENE (tick)      -> Yalnızca 1. Kapı (Tuzak - 0°, Bypass kapalı) çalışır.
      - FARKLI CANLI     -> Doğrudan 2. Kapı (Bypass - 180°, Tuzak kapalı) çalışır (1. Kapı AÇILMAZ!).
    """

    def __init__(self, host="127.0.0.1", port=1883):
        self.connected = False
        self.client = None
        self._lock = threading.Lock()
        if mqtt is None:
            return
        try:
            client = mqtt.Client(client_id="ticktrap-edgeai-3d-twin")
            client.on_connect = self._on_connect
            client.on_disconnect = self._on_disconnect
            client.connect_async(host, port, keepalive=30)
            client.loop_start()
            if getattr(client, "_thread", None) is not None:
                client._thread.daemon = True
            self.client = client
        except Exception:
            self.client = None

    def _on_connect(self, client, userdata, flags, rc):
        self.connected = rc == 0

    def _on_disconnect(self, client, userdata, rc):
        self.connected = False

    def close(self):
        if self.client:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass

    def publish_diverter_action(self, system_decision: str, confidence: float):
        if not self.client or not self.connected or system_decision == "empty":
            return

        def _worker():
            with self._lock:
                mqtt_lbl = "tick" if system_decision == "tick" else "not_tick"
                self.client.publish(
                    "ticktrap/vision/decision",
                    json.dumps({
                        "label": mqtt_lbl,
                        "confidence": round(confidence, 4),
                        "simulated": False,
                        "source": "simulator",
                        "ts": int(time.time()),
                    }),
                    qos=1,
                )

                def pub_gate(gid: int, state: str, msg: str):
                    self.client.publish(
                        f"ticktrap/gate/{gid}/state",
                        json.dumps({
                            "state": state,
                            "message": msg,
                            "event": "state_change",
                            "source": "simulator",
                            "ts": int(time.time()),
                        }),
                        qos=1,
                        retain=True,
                    )

                if system_decision == "tick":
                    # KENE -> Bypass (2) kapalı tutulur, yalnızca Tuzak (1) açılır
                    pub_gate(2, "closed", "Bypass (Farklı Canlı) kanalı kapatıldı")
                    pub_gate(1, "opening", "Servo -> 0°: Tuzak kanalı açılıyor")
                    time.sleep(GATE_OPENING_MS / 1000.0)
                    pub_gate(1, "open", "Tuzak AÇIK · Bypass KAPALI")
                    time.sleep((GATE_HOLD_MS + 1100) / 1000.0)
                    pub_gate(1, "closing", "Servo -> 90°: Tuzak kapanıyor")
                    time.sleep(GATE_CLOSING_MS / 1000.0)
                    pub_gate(1, "closed", "Kene tuzakta izole edildi")
                else:
                    # FARKLI CANLI -> Tuzak (1) kapalı tutulur, doğrudan Bypass (2) açılır
                    pub_gate(1, "closed", "Tuzak kanalı kapatıldı")
                    pub_gate(2, "opening", "Servo -> 180°: Farklı Canlı (Bypass) açılıyor")
                    time.sleep(GATE_OPENING_MS / 1000.0)
                    pub_gate(2, "open", "Farklı Canlı AÇIK · Tuzak KAPALI")
                    time.sleep((GATE_HOLD_MS + 1100) / 1000.0)
                    pub_gate(2, "closing", "Servo -> 90°: Tahliye tamamlandı, kapanıyor")
                    time.sleep(GATE_CLOSING_MS / 1000.0)
                    pub_gate(2, "closed", "Farklı canlı doğaya tahliye edildi")

        threading.Thread(target=_worker, daemon=True).start()


engine: TickDetectorEngine = None
mqtt_bridge: OptionalMqttBridge = None
usb_cam: Esp32UsbCamera = None
LATEST_CAM_EVENT = {"seq": 0, "result": None}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine, mqtt_bridge, usb_cam
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    engine = TickDetectorEngine()
    mqtt_bridge = OptionalMqttBridge()
    usb_cam = Esp32UsbCamera(port="COM7", baud=921600)
    yield
    if usb_cam:
        usb_cam.close()
    if mqtt_bridge:
        mqtt_bridge.close()


app = FastAPI(title="TickTrap 3B Dijital İkiz ve Algılama Stüdyosu", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/api/info")
def get_info():
    report = {}
    if REPORT_PATH.exists():
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    return {
        "model": report.get("model", "MobileNetV2 · Semantik Konumlandırma (224×224)"),
        "metrics": report.get("metrics", engine.metrics),
        "mqtt_connected": bool(mqtt_bridge and mqtt_bridge.connected),
        "gallery": report.get("test_results", []),
    }


@app.get("/api/image")
def get_test_image(rel_path: str = Query(...)):
    safe_path = (DATASET_DIR / rel_path).resolve()
    if not str(safe_path).startswith(str(DATASET_DIR.resolve())) or not safe_path.is_file():
        raise HTTPException(status_code=404, detail="Gorsel bulunamadi")
    return FileResponse(safe_path, media_type="image/jpeg")


@app.post("/api/predict-sample")
def predict_sample(rel_path: str = Query(...), enhance: str = Query("auto")):
    safe_path = (DATASET_DIR / rel_path).resolve()
    if not str(safe_path).startswith(str(DATASET_DIR.resolve())) or not safe_path.is_file():
        raise HTTPException(status_code=404, detail="Gorsel bulunamadi")
    pil_img = Image.open(safe_path).convert("RGB")
    res = engine.analyze_image(pil_img, enhance_mode=enhance)
    if mqtt_bridge:
        mqtt_bridge.publish_diverter_action(res["system_decision"], res["confidence"])
    res["mqtt_published"] = bool(mqtt_bridge and mqtt_bridge.connected)
    return res


@app.post("/api/predict-upload")
async def predict_upload(file: UploadFile = File(...), enhance: str = Form("auto")):
    raw = await file.read()
    try:
        pil_img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gecersiz gorsel dosyasi: {exc}")
    res = engine.analyze_image(pil_img, enhance_mode=enhance)
    if mqtt_bridge:
        mqtt_bridge.publish_diverter_action(res["system_decision"], res["confidence"])
    res["mqtt_published"] = bool(mqtt_bridge and mqtt_bridge.connected)
    return res


@app.get("/api/esp32-preview")
def esp32_preview_frame(port: str = Query("COM7")):
    if usb_cam.port != port:
        usb_cam.close()
        usb_cam.port = port
    try:
        jpg = usb_cam.grab_jpeg(mode="PREVIEW", timeout_s=2.5)
        return Response(content=jpg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.post("/api/esp32-set")
def esp32_set_param(var: str = Query(...), val: int = Query(...), port: str = Query("COM7")):
    if usb_cam.port != port:
        usb_cam.close()
        usb_cam.port = port
    ok = usb_cam.set_param(var, val)
    return {"ok": ok, "var": var, "val": val}


@app.post("/api/esp32-snap-predict")
def esp32_snap_and_predict(
    hd: bool = Query(True),
    enhance: str = Query("high"),
    port: str = Query("COM7"),
):
    if usb_cam.port != port:
        usb_cam.close()
        usb_cam.port = port
    try:
        try:
            jpg = usb_cam.grab_jpeg(mode="CAPTURE_HD" if hd else "CAPTURE", timeout_s=3.8)
        except Exception:
            # Kartta önceki sketch yüklüyse standart CAPTURE moduna zarifçe düş
            jpg = usb_cam.grab_jpeg(mode="CAPTURE", timeout_s=3.5)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"ESP32-S3 kamerasina ({port}) ulasilamadi. USB kablosunun USB-UART girisine takili oldugunu kontrol edin. ({exc})",
        )

    (CAPTURES_DIR / "esp32_son_cekim.jpg").write_bytes(jpg)
    pil_img = Image.open(io.BytesIO(jpg)).convert("RGB")
    res = engine.analyze_image(pil_img, enhance_mode=enhance, is_camera_stream=True)
    if mqtt_bridge:
        mqtt_bridge.publish_diverter_action(res["system_decision"], res["confidence"])
    res["mqtt_published"] = bool(mqtt_bridge and mqtt_bridge.connected)
    res["captured_jpeg_base64"] = "data:image/jpeg;base64," + base64.b64encode(jpg).decode("ascii")
    res["captured_at"] = time.strftime("%H:%M:%S")
    LATEST_CAM_EVENT["seq"] += 1
    res["cam_seq"] = LATEST_CAM_EVENT["seq"]
    LATEST_CAM_EVENT["result"] = res
    return res


@app.post("/api/sentinel-reset")
def sentinel_reset():
    engine.reset_background_reference()
    return {"ok": True}


@app.post("/api/sentinel-check-esp32")
def sentinel_check_esp32(enhance: str = Query("auto"), port: str = Query("COM7")):
    """
    Sensörsüz Akıllı Bekçi: Kameradan tek hafif kare alır, 4.8 KB (80x60) özetle karşılaştırır.
    Değişim yoksa yapay zekâyı çalıştırmadan anında döner (sıfır kasma, sıfır ısınma).
    Sahneye canlı/nesne girdiğinde doğrudan fark kutusuna odaklanıp analizi başlatır.
    """
    if usb_cam.port != port:
        usb_cam.close()
        usb_cam.port = port
    try:
        jpg = usb_cam.grab_jpeg(mode="PREVIEW", timeout_s=2.5)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    pil_img = Image.open(io.BytesIO(jpg)).convert("RGB")
    chk = engine.check_sentinel_frame(pil_img)
    if not chk["triggered"]:
        return {
            "triggered": False,
            "calibrated": chk.get("calibrated", False),
            "active_cells": chk["active_cells"],
        }

    res = engine.analyze_image(
        pil_img,
        enhance_mode=enhance,
        is_camera_stream=True,
        motion_hint_box=chk["motion_box"],
    )
    if mqtt_bridge:
        mqtt_bridge.publish_diverter_action(res["system_decision"], res["confidence"])
    res["mqtt_published"] = bool(mqtt_bridge and mqtt_bridge.connected)
    res["captured_at"] = time.strftime("%H:%M:%S")
    LATEST_CAM_EVENT["seq"] += 1
    res["cam_seq"] = LATEST_CAM_EVENT["seq"]
    LATEST_CAM_EVENT["result"] = res
    return {"triggered": True, "active_cells": chk["active_cells"], "result": res}


@app.post("/api/sentinel-check-upload")
async def sentinel_check_upload(file: UploadFile = File(...), enhance: str = Form("auto")):
    raw = await file.read()
    try:
        pil_img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Gecersiz gorsel: {exc}")

    chk = engine.check_sentinel_frame(pil_img)
    if not chk["triggered"]:
        return {
            "triggered": False,
            "calibrated": chk.get("calibrated", False),
            "active_cells": chk["active_cells"],
        }

    res = engine.analyze_image(
        pil_img,
        enhance_mode=enhance,
        is_camera_stream=True,
        motion_hint_box=chk["motion_box"],
    )
    if mqtt_bridge:
        mqtt_bridge.publish_diverter_action(res["system_decision"], res["confidence"])
    res["mqtt_published"] = bool(mqtt_bridge and mqtt_bridge.connected)
    return {"triggered": True, "active_cells": chk["active_cells"], "result": res}


@app.get("/api/latest-camera-event")
def get_latest_camera_event(since_seq: int = Query(0)):
    if LATEST_CAM_EVENT["seq"] > since_seq and LATEST_CAM_EVENT["result"] is not None:
        return {"updated": True, "seq": LATEST_CAM_EVENT["seq"], "result": LATEST_CAM_EVENT["result"]}
    return {"updated": False, "seq": LATEST_CAM_EVENT["seq"]}


@app.get("/", response_class=HTMLResponse)
def index_page():
    ui_file = STATIC_DIR / "app_ui.html"
    if not ui_file.exists():
        return HTMLResponse("<h3>UI dosyasi yukleniyor...</h3>")
    return HTMLResponse(ui_file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8090, log_level="info")
