import json
import cv2
import numpy as np
import time
import mss
import serial
import keyboard  # Pastikan dijalankan dengan hak administrator di Windows
import os
import logging
import sys
from datetime import datetime
from threading import Lock

# Setup logging ke file
logging.basicConfig(
    filename='app_debug.log',  # File log (akan dibuat di folder exe)
    level=logging.DEBUG,       # Level debug
    format='%(asctime)s - %(levelname)s - %(message)s'
)

# Redirect stdout dan stderr ke log (agar semua print ke file)
class LoggerWriter:
    def __init__(self, logger, level):
        self.logger = logger
        self.level = level
    def write(self, message):
        if message.strip():
            self.logger.log(self.level, message.strip())
    def flush(self):
        pass

sys.stdout = LoggerWriter(logging.getLogger(), logging.INFO)
sys.stderr = LoggerWriter(logging.getLogger(), logging.ERROR)

CONFIG_PATH = "config.json"


def load_config(path: str) -> dict:
    if not os.path.exists(path):
        print(f"File konfigurasi '{path}' tidak ditemukan. Membuat file default...")
        default_config = {
            "template_image_path": "template/cool.png",
            "match_threshold": 0.9,
            "scales": [0.8, 1.0],
            "serial_port": "COM7",
            "roi": {"top": 711, "left": 545, "width": 274, "height": 37},
            "initial_cooldown": 200,
            "hotkey_cooldowns": {
                "f1": 400, "f2": 350, "f3": 300, "f4": 250,
                "f5": 200, "f6": 150, "f7": 100, "f8": 50, "f9": 0
            },
            "save_match_image": False,
            "match_save_dir": "debug_captures",
            "idle_mode": True,
            "idle_timeout": 3.0,
            "enable_control_hotkeys": True,
            "control_hotkeys": {
                "ctrl+f1": "script_on",
                "ctrl+f2": "script_off",
                "ctrl+f3": "space_on",
                "ctrl+f4": "space_off"
            }
        }
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(default_config, handle, indent=4)
            print(f"File '{path}' berhasil dibuat dengan konfigurasi default.")
        except Exception as exc:
            print(f"Gagal membuat file '{path}': {exc}")
            sys.exit()
        return default_config
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        print(f"Error: Gagal membaca '{path}' -> {exc}")
    sys.exit()


config = load_config(CONFIG_PATH)

TEMPLATE_IMAGE_PATH = config.get("template_image_path", "template/cool.png")
MATCH_THRESHOLD = float(config.get("match_threshold", 0.90))
SCALES = [float(scale) for scale in config.get("scales", [0.8, 1.0])]
Leonardo_PORT = config.get("serial_port", "COM7")
roi_config = config.get("roi", {"top": 711, "left": 545, "width": 274, "height": 37})
ROI = {key: int(roi_config[key]) for key in ("top", "left", "width", "height")}
COOLDOWN = float(config.get("initial_cooldown", 200)) / 1000
HOTKEY_COOLDOWNS = {
    key.lower(): float(value) / 1000
    for key, value in config.get(
        "hotkey_cooldowns",
        {
            "f1": 400,
            "f2": 350,
            "f3": 300,
            "f4": 250,
            "f5": 200,
            "f6": 150,
            "f7": 100,
            "f8": 50,
            "f9": 0,
        },
    ).items()
}
SAVE_MATCH_IMAGE = bool(config.get("save_match_image", False))
MATCH_SAVE_DIR = config.get("match_save_dir", "debug_captures")
IDLE_MODE = bool(config.get("idle_mode", True))
IDLE_TIMEOUT = float(config.get("idle_timeout", 3.0))
ENABLE_CONTROL_HOTKEYS = bool(config.get("enable_control_hotkeys", True))
CONTROL_HOTKEYS = config.get("control_hotkeys", {
    "ctrl+f1": "script_on",
    "ctrl+f2": "script_off",
    "ctrl+f3": "space_on",
    "ctrl+f4": "space_off"
})

# Fungsi untuk menghubungkan ke Leonardo
def hubungkan_ke_Leonardo(port):
    try:
        Leonardo = serial.Serial(port=port, baudrate=9600, timeout=1)
        print(f"Berhasil terhubung ke Leonardo di port {port}")
        time.sleep(2)  # Beri waktu agar koneksi stabil
        return Leonardo
    except serial.SerialException:
        print(f"Error: Gagal terhubung ke {port}. Pastikan port sudah benar dan tidak digunakan program lain.")
        return None


def atur_cooldown(label: str, value: float) -> None:
    global COOLDOWN
    COOLDOWN = value
    print(f"Cooldown diatur {label.upper()} -> {value*1000:.0f}ms")

print("Membaca gambar template...")
# Muat gambar template yang ingin dicari
try:
    template = cv2.imread(TEMPLATE_IMAGE_PATH, cv2.IMREAD_COLOR)
    if template is None:
        raise FileNotFoundError(f"File gambar '{TEMPLATE_IMAGE_PATH}' tidak ditemukan. Pastikan file berada di folder yang sama dengan skrip ini.")
    
    # Ambil dimensi template
    template_h, template_w = template.shape[:2]
    print(f"Template '{TEMPLATE_IMAGE_PATH}' berhasil dimuat. Ukuran: {template_w}x{template_h} piksel.")

    print("Membuat template dengan berbagai skala...")
    scaled_templates = []
    for scale in SCALES:
        scaled = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        scaled_templates.append((scale, scaled))
    print(f"Template siap dengan {len(scaled_templates)} skala.")

except FileNotFoundError as e:
    print(e)
    exit() # Hentikan program jika file tidak ada

# Variabel untuk idle detection
last_input_time = time.time()
idle = False
state_lock = Lock()
interaction_hook = None
space_suppressed = False
space_hook = None

# Key yang dihitung sebagai interaksi (arrow + numpad)
INTERACTION_KEYS = {
    "up", "down", "left", "right",
    "num 0", "num 1", "num 2", "num 3", "num 4",
    "num 5", "num 6", "num 7", "num 8", "num 9",
}
INTERACTION_SCANCODES = {
    72, 80, 75, 77,  # panah: atas, bawah, kiri, kanan
    82, 79, 80, 81, 75, 76, 77, 71, 72, 73,  # numpad 0-9
}


def reset_idle_state(event=None):
    global last_input_time, idle
    with state_lock:
        last_input_time = time.time()
        if idle:
            print("Deteksi interaksi keyboard, melanjutkan capture")
            idle = False


def on_interaction_event(event):
    if event.event_type != "down":
        return
    if event.name in INTERACTION_KEYS or event.scan_code in INTERACTION_SCANCODES:
        reset_idle_state()


def register_interaction_hooks():
    global interaction_hook
    if interaction_hook is not None:
        return
    try:
        interaction_hook = keyboard.hook(on_interaction_event, suppress=False)
    except Exception as exc:
        interaction_hook = None
        print(f"Gagal mendaftarkan hook global: {exc}")


def remove_interaction_hooks():
    global interaction_hook
    if interaction_hook is not None:
        keyboard.unhook(interaction_hook)
        interaction_hook = None


def toggle_space_suppress(enable: bool):
    global space_suppressed, space_hook
    if enable and not space_suppressed:
        def on_space_press(event):
            return False  # Suppress
        try:
            space_hook = keyboard.on_press_key('space', on_space_press, suppress=True)
            space_suppressed = True
            print("Suppress spasi: ON")
        except Exception as exc:
            print(f"Gagal aktifkan suppress spasi: {exc}")
    elif not enable and space_suppressed:
        if space_hook is not None:
            keyboard.unhook_key('space')
            space_hook = None
        space_suppressed = False
        print("Suppress spasi: OFF")


def toggle_script(enable: bool):
    global idle
    with state_lock:
        idle = not enable
        if enable:
            print("Script: ON (capture aktif)")
        else:
            print("Script: OFF (capture pause)")

# Hubungkan ke Leonardo
Leonardo = hubungkan_ke_Leonardo(Leonardo_PORT)
if not Leonardo:
    exit()

print(f"\nMemulai pencarian di ROI: {ROI}. Tekan Ctrl+C untuk berhenti.")

if SAVE_MATCH_IMAGE:
    os.makedirs(MATCH_SAVE_DIR, exist_ok=True)

if IDLE_MODE:
    register_interaction_hooks()

# Daftarkan hotkey global untuk mengatur cooldown
for key, value in HOTKEY_COOLDOWNS.items():
    keyboard.add_hotkey(key, atur_cooldown, args=(key, value))
print("Hotkey cooldown aktif:")
for key, value in HOTKEY_COOLDOWNS.items():
    print(f"  {key.upper()} -> {value*1000:.0f}ms")
print("Tekan hotkey kapan saja (jendela tidak perlu fokus) untuk mengubah cooldown.")

# Daftarkan hotkey baru
if ENABLE_CONTROL_HOTKEYS:
    for key, action in CONTROL_HOTKEYS.items():
        if action == "script_on":
            keyboard.add_hotkey(key, lambda: toggle_script(True))
        elif action == "script_off":
            keyboard.add_hotkey(key, lambda: toggle_script(False))
        elif action == "space_on":
            keyboard.add_hotkey(key, lambda: toggle_space_suppress(True))
        elif action == "space_off":
            keyboard.add_hotkey(key, lambda: toggle_space_suppress(False))
    print("Hotkey kontrol aktif:")
    for key, action in CONTROL_HOTKEYS.items():
        print(f"  {key.upper()}: {action}")
else:
    print("Hotkey kontrol dinonaktifkan.")

# Inisialisasi mss di luar loop untuk performa lebih baik
sct = mss.mss()

try:
    while True:
        if IDLE_MODE:
            with state_lock:
                idle_time = time.time() - last_input_time
                if idle_time >= IDLE_TIMEOUT and not idle:
                    print("Tidak ada interaksi keyboard, menghentikan capture sementara...")
                    idle = True
                current_idle = idle
            if current_idle:
                time.sleep(0.2)
                continue

        # 1. Ambil screenshot hanya di ROI
        screenshot = sct.grab(ROI)
        screenshot_np = np.frombuffer(screenshot.bgra, dtype=np.uint8).reshape((screenshot.height, screenshot.width, 4))
        screenshot_bgr = cv2.cvtColor(screenshot_np, cv2.COLOR_BGRA2BGR)

        # 2. Lakukan pencocokan template dengan berbagai skala
        max_match = 0
        best_location = None
        best_template = None
        for scale, scaled in scaled_templates:
            # Lewati jika template terlalu besar
            if scaled.shape[0] > screenshot_bgr.shape[0] or scaled.shape[1] > screenshot_bgr.shape[1]:
                continue
            result = cv2.matchTemplate(screenshot_bgr, scaled, cv2.TM_CCOEFF_NORMED)
            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
            if max_val > max_match:
                max_match = max_val
                best_location = max_loc
                best_template = scaled
        
        # 3. Periksa apakah nilai kecocokan tertinggi melebihi ambang batas
        if max_match >= MATCH_THRESHOLD:
            time.sleep(COOLDOWN)
            print(f"Kecocokan: {max_match*100:.2f}%")
            if SAVE_MATCH_IMAGE and best_location is not None and best_template is not None:
                match_h, match_w = best_template.shape[:2]
                top_left = best_location
                bottom_right = (top_left[0] + match_w, top_left[1] + match_h)
                debug_image = screenshot_bgr.copy()
                cv2.rectangle(debug_image, top_left, bottom_right, (0, 255, 0), 2)
                cv2.putText(
                    debug_image,
                    f"{max_match*100:.1f}%",
                    (top_left[0], max(top_left[1] - 5, 10)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 255, 0),
                    1,
                    cv2.LINE_AA,
                )
                filename = datetime.now().strftime("match_%Y%m%d_%H%M%S_%f.png")
                save_path = os.path.join(MATCH_SAVE_DIR, filename)
                cv2.imwrite(save_path, debug_image)
                print(f"  -> Debug disimpan di {save_path}")
            #time.sleep(random.uniform(0.2, 0.35))  # Delay acak antara 0.2-0.35 detik
            
            # Kirim perintah 's' ke Leonardo
            Leonardo.write(b's')
            Leonardo.flush()  # Pastikan data dikirim segera
            
            # last_detection = time.time()  # Dihilangkan

except KeyboardInterrupt:
    print("\nProgram dihentikan oleh pengguna.")
except Exception as e:
    print(f"\nTerjadi error: {e}")
finally:
    sct.close()  # Tutup mss
    keyboard.clear_all_hotkeys()
    if IDLE_MODE:
        remove_interaction_hooks()
    if space_suppressed:
        toggle_space_suppress(False)  # Pastikan unhook spasi
    if Leonardo and Leonardo.is_open:
        Leonardo.close()
        print("Koneksi ke Leonardo ditutup.")