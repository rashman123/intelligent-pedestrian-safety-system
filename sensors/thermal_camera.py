import usb.core
import usb.util
import numpy as np
import cv2
import time

WIDTH = 256
HEIGHT = 192
ROWS = {0, 28, 56, 84, 112, 140, 168}


class ThermalCamera:

    def frames(self):

        cam = usb.core.find(
            idVendor=0x04b4,
            idProduct=0x000a
        )

        if cam is None:
            raise RuntimeError("Thermal camera not found")

        frame = np.zeros(
            (HEIGHT, WIDTH), dtype=np.uint16
        )

        received = set()
        calibration = []
        background = None
        start = None

        try:
            cam.set_configuration(1)
            usb.util.claim_interface(cam, 0)

            cam.set_interface_altsetting(
                interface=0,
                alternate_setting=1
            )

            cam.write(
                0x06,
                bytes.fromhex("80 81"),
                timeout=2000
            )

            print("Thermal camera streaming started",
                  flush=True)

            while True:

                try:
                    raw = bytes(cam.read(
                        0x82, 65536, timeout=1000
                    ))
                except usb.core.USBTimeoutError:
                    received.clear()
                    continue

                if len(raw) != 14348:
                    continue

                if raw[6] != 1:
                    continue

                row = int.from_bytes(
                    raw[8:10], "little"
                ) - 1

                if row not in ROWS:
                    continue

                if row == 0:
                    received.clear()

                if not received and row != 0:
                    continue

                pixels = np.frombuffer(
                    raw[12:], dtype="<u2"
                )

                rows = min(28, HEIGHT - row)

                frame[row:row+rows] = pixels[
                    :rows * WIDTH
                ].reshape(rows, WIDTH)

                received.add(row)

                if received != ROWS:
                    continue

                received.clear()

                image = frame.astype(np.float32)

                if background is None:

                    if start is None:
                        start = time.monotonic()

                    if len(calibration) < 150:
                        calibration.append(image.copy())

                    if time.monotonic() - start >= 5:
                        background = np.median(
                            calibration, axis=0
                        )
                        calibration.clear()

                        print("Calibration completed",
                              flush=True)

                    preview = np.zeros(
                        (256, 192, 3), dtype=np.uint8
                    )

                    cv2.putText(
                        preview, "CALIBRATING...",
                        (5, 120),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (255, 255, 255), 1
                    )

                    yield preview
                    continue

                corrected = image - background

                corrected = cv2.GaussianBlur(
                    corrected, (3, 3), 0
                )

                low, high = np.percentile(
                    corrected, [2, 98]
                )

                gray = np.clip(
                    (corrected - low) * 255
                    / max(high - low, 1),
                    0, 255
                ).astype(np.uint8)

                gray = cv2.medianBlur(gray, 3)

                gray = cv2.rotate(
                    gray, cv2.ROTATE_90_CLOCKWISE
                )

                yield cv2.cvtColor(
                    gray, cv2.COLOR_GRAY2BGR
                )

        finally:
            usb.util.dispose_resources(cam)
