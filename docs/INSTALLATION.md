# COE512 Phase 2 — Installation and reproduction guide

Intelligent Pedestrian Safety System, KFUPM, T261.
Team: Omar Fallatah, Abdulrahman S. Aloraini, Rashman Ibn Rahman.

## Package status
Actual Raspberry Pi source, model weights, dependency snapshot, four original controller CSV logs, thermal capture timestamps and Phase 1 result tables are included. Python caches and backup HTML were omitted. The development secret key was replaced with an environment-based setting; control and sensor code are unchanged.

## Environment and installation
Raspberry Pi 4, Debian 13, Python 3.13. Tested environment reported in the conversation: torch 2.15.0+cpu, torchvision 0.29.2+cpu, OpenCV 5.1.0, Ultralytics 8.4.226, Django 6.1.4, PyUSB 1.3.1, PySerial 3.5.

```sh
sudo apt update
sudo apt install python3-venv python3-pip python3-lgpio python3-gpiozero libusb-1.0-0
python3 -m venv --system-site-packages yolo_env
source yolo_env/bin/activate
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install django ultralytics pyusb pyserial opencv-python numpy
```
Fresh installation has not been independently tested. Prefer the exact dependency snapshot from the Pi.

## Hardware
NOHAWK USB 04b4:000a, interface 0 alternate 1, bulk IN 0x82, OUT 0x06. HC-SR04 trigger BCM23, echo BCM24 through a 5 V to 3.3 V divider, common ground. Radar UART /dev/serial0 at 256000 baud; verify voltage compatibility, cross TX/RX and share ground. Enable UART hardware and disable serial login console in raspi-config. Reboot. For USB access create /etc/udev/rules.d/99-nohawk.rules with:
```
SUBSYSTEM=="usb", ATTR{idVendor}=="04b4", ATTR{idProduct}=="000a", MODE="0660", GROUP="plugdev"
```
Reload udev rules, reconnect camera and ensure user belongs to plugdev, dialout and gpio groups.

## Run and reproduce
Extract actual source, activate environment, place model in project root. Run `python manage.py migrate` and `python manage.py check`. Set ALLOWED_HOSTS to Pi LAN address. Run `python manage.py runserver 0.0.0.0:8080 --noreload` on trusted LAN. Open http://PI_IP:8080. Keep camera stationary and scene empty for initial calibration. Endpoints /video/ (MJPEG), /api/live/ (JSON). Source modules: sensors/thermal_camera.py (USB decoding), control/system_engine.py (sensor workers, inference, rules, logging), dashboard/views.py (API), dashboard/templates/dashboard/index.html (UI).

STOP for stale/unavailable sensor or ultrasonic <=30 cm or radar <=0.30 m. SLOW for ultrasonic <=100 cm, radar <=1 m or person detected. Otherwise NORMAL. Simulated PWM 0/40/100 percent, RPM 0/80/200. Test with flat object 1.2–1.8 m away and no nearby target, then 50–80 cm, then 10–20 cm. Check logs. These thresholds are experimental, not validated for real motion. Do not connect a physical motor to this simulation software.

## Data
Original thermal capture archive NOHAWK_60SEC.zip should be uploaded to KFUPM OneDrive with appropriate access permissions. Include shareable link in submission. Phase 1 CSV tables are original training/evaluation outputs, not live controller logs. Obtain original OCR analysis tables from team if available. Physical actuation and separate microcontroller remain pending.

## Configuration note
Set DJANGO_SECRET_KEY to a new random value for any deployment. The included fallback is for local demonstration only. The full requirements.txt is an environment snapshot, not a portable lockfile; use the installation commands above first.
