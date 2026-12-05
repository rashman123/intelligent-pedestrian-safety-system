import os
import time
import math
import struct
import threading
import csv
import copy
from pathlib import Path

import cv2
import serial
import torch

os.environ["GPIOZERO_PIN_FACTORY"] = "lgpio"

from gpiozero import DistanceSensor
from ultralytics import YOLO
from sensors.thermal_camera import ThermalCamera

BASE = Path(__file__).resolve().parent.parent

lock = threading.Lock()
started = False
latest_image = None
latest_jpeg = None
image_seq = 0

state = {
    "ultrasonic_cm": None,
    "targets": [],
    "persons": None,
    "confidence": None,
    "fps": 0,
    "latency_ms": 0,
    "camera_time": 0,
    "ultrasonic_time": 0,
    "radar_time": 0,
    "yolo_time": 0,
    "camera_status": "Starting",
    "radar_status": "Starting",
    "ultrasonic_status": "Starting",
    "yolo_status": "Starting",
    "decision": "STOP",
    "reason": "System initializing",
    "pwm": 0,
    "rpm": 0
}


def update(**values):
    with lock:
        state.update(values)


def snapshot():
    with lock:
        data = copy.deepcopy(state)

    now = time.monotonic()

    for key in ["camera", "radar", "ultrasonic", "yolo"]:
        data[key + "_healthy"] = (
            now - data[key + "_time"] < 2
            and data[key + "_status"] == "Running"
        )

    if not all(data[k + "_healthy"] for k in
               ["camera", "radar", "ultrasonic", "yolo"]):
        data.update(
            decision="STOP", pwm=0, rpm=0,
            reason="Sensor unavailable or stale"
        )

    return data


def camera_worker():
    global latest_image, image_seq

    try:
        update(camera_status="Calibrating")
        for frame in ThermalCamera().frames():
            # Existing decoder returns a black calibration
            # screen with text before real frames.
            with lock:
                latest_image = frame.copy()
                image_seq += 1
                state["camera_time"] = time.monotonic()

            # Allow initial calibration to finish.
            if image_seq == 1:
                first_frame = time.monotonic()

            if time.monotonic() - first_frame > 6:
                update(camera_status="Running")

    except Exception as e:
        update(camera_status=str(e))
        print("Camera error:", e, flush=True)


def yolo_worker():
    global latest_jpeg

    try:
        torch.set_num_threads(3)

        model = YOLO(
            str(BASE / "yolo26_infrared_best.pt")
        )

        last_seq = -1

        while True:

            with lock:
                seq = image_seq
                ready = state["camera_status"] == "Running"
                frame = (
                    latest_image.copy()
                    if latest_image is not None
                    and seq != last_seq and ready
                    else None
                )
                captured_at = state["camera_time"]

            if frame is None:
                time.sleep(0.02)
                continue

            last_seq = seq
            start = time.perf_counter()

            result = model.predict(
                frame,
                imgsz=320,
                conf=0.25,
                device="cpu",
                verbose=False
            )[0]

            elapsed = time.perf_counter() - start

            persons = len(result.boxes)
            confidence = (
                float(result.boxes.conf.max())
                if persons else 0.0
            )

            annotated = result.plot()
            annotated = cv2.resize(
                annotated, (480, 640)
            )

            ok, jpg = cv2.imencode(
                ".jpg", annotated,
                [cv2.IMWRITE_JPEG_QUALITY, 85]
            )

            if ok:
                with lock:
                    latest_jpeg = jpg.tobytes()

                    state.update(
                        persons=persons,
                        confidence=confidence,
                        fps=round(1 / max(elapsed, 0.001), 2),
                        latency_ms=round(elapsed * 1000, 1),
                        yolo_time=captured_at,
                        yolo_status="Running"
                    )

    except Exception as e:
        update(yolo_status=str(e))
        print("YOLO error:", e, flush=True)


def ultrasonic_worker():

    sensor = None

    try:
        sensor = DistanceSensor(
            echo=24,
            trigger=23,
            max_distance=2,
            queue_len=5
        )

        while True:

            distance = round(sensor.distance * 100, 2)

            if 2 <= distance < 199.9:
                update(
                    ultrasonic_cm=distance,
                    ultrasonic_time=time.monotonic(),
                    ultrasonic_status="Running"
                )
            else:
                update(
                    ultrasonic_cm=None,
                    ultrasonic_status="No reliable echo"
                )

            time.sleep(0.15)

    except Exception as e:
        update(ultrasonic_status=str(e))
        print("Ultrasonic error:", e, flush=True)

    finally:
        if sensor is not None:
            sensor.close()


def signed_value(value):
    magnitude = value & 0x7FFF
    return magnitude if value & 0x8000 else -magnitude


def radar_worker():

    header = bytes.fromhex("AA FF 03 00")
    tail = bytes.fromhex("55 CC")
    buffer = bytearray()

    try:
        with serial.Serial(
            "/dev/serial0",
            256000,
            timeout=0.2
        ) as ser:

            while True:

                buffer.extend(
                    ser.read(ser.in_waiting or 1)
                )

                while True:

                    start = buffer.find(header)

                    if start < 0:
                        buffer = buffer[-3:]
                        break

                    del buffer[:start]

                    if len(buffer) < 30:
                        break

                    if buffer[28:30] != tail:
                        del buffer[0]
                        continue

                    frame = bytes(buffer[:30])
                    del buffer[:30]

                    targets = []

                    for i in range(3):

                        block = frame[
                            4+i*8:12+i*8
                        ]

                        if block == bytes(8):
                            continue

                        x, y, speed, resolution = (
                            struct.unpack("<HHHH", block)
                        )

                        x = signed_value(x) / 1000
                        y = signed_value(y) / 1000
                        speed = signed_value(speed) / 100

                        targets.append({
                            "id": i+1,
                            "x": round(x, 3),
                            "y": round(y, 3),
                            "distance": round(
                                math.hypot(x, y), 3
                            ),
                            "speed": round(speed, 3)
                        })

                    update(
                        targets=targets,
                        radar_time=time.monotonic(),
                        radar_status="Running"
                    )

    except Exception as e:
        update(radar_status=str(e))
        print("Radar error:", e, flush=True)


def control_worker():

    folder = BASE / "logs"
    folder.mkdir(exist_ok=True)

    path = folder / time.strftime(
        "experiment_%Y%m%d_%H%M%S.csv"
    )

    last_log = 0

    with open(path, "w", newline="") as file:

        writer = csv.writer(file)

        writer.writerow([
            "timestamp",
            "ultrasonic_cm",
            "radar_distance_m",
            "persons",
            "confidence",
            "inference_ms",
            "decision",
            "reason",
            "commanded_pwm",
            "simulated_rpm"
        ])

        while True:

            s = snapshot()

            healthy = all(
                s[k + "_healthy"]
                for k in [
                    "camera", "radar",
                    "ultrasonic", "yolo"
                ]
            )

            u = s["ultrasonic_cm"]

            r = min(
                [t["distance"] for t in s["targets"]],
                default=float("inf")
            )

            persons = s["persons"] or 0

            if not healthy or u is None:
                decision = "STOP"
                reason = "Sensor unavailable or stale"
                pwm = 0

            elif u <= 30 or r <= 0.30:
                decision = "STOP"
                reason = "Critical obstacle distance"
                pwm = 0

            elif u <= 100 or r <= 1.0 or persons > 0:
                decision = "SLOW"
                reason = "Pedestrian or nearby obstacle"
                pwm = 40

            else:
                decision = "NORMAL"
                reason = "Path clear"
                pwm = 100

            rpm = pwm * 2

            update(
                decision=decision,
                reason=reason,
                pwm=pwm,
                rpm=rpm
            )

            if time.monotonic() - last_log >= 1:

                writer.writerow([
                    time.strftime("%Y-%m-%d %H:%M:%S"),
                    u,
                    r if math.isfinite(r) else "",
                    s["persons"],
                    s["confidence"],
                    s["latency_ms"],
                    decision,
                    reason,
                    pwm,
                    rpm
                ])

                file.flush()
                last_log = time.monotonic()

            time.sleep(0.1)


def start_system():

    global started

    with lock:
        if started:
            return
        started = True

    for worker in [
        camera_worker,
        yolo_worker,
        ultrasonic_worker,
        radar_worker,
        control_worker
    ]:
        threading.Thread(
            target=worker,
            daemon=True
        ).start()


def video_stream():

    while True:

        with lock:
            jpg = latest_jpeg

        if jpg is not None:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + jpg + b"\r\n"
            )

        time.sleep(0.08)
