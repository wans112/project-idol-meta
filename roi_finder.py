import cv2
import numpy as np
import mss
import time

def find_roi():
    print("Siapkan layar game Anda. Screenshot akan diambil dalam 3 detik...")
    time.sleep(3)  # Delay 3 detik agar user siap
    
    # Ambil screenshot penuh
    with mss.mss() as sct:
        monitor = sct.monitors[1]
        screenshot = sct.grab(monitor)
        img = np.frombuffer(screenshot.bgra, dtype=np.uint8).reshape((screenshot.height, screenshot.width, 4))
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    # Pilih ROI
    roi = cv2.selectROI("Pilih ROI untuk Perfect Catch", img, fromCenter=False, showCrosshair=True)
    cv2.destroyAllWindows()

    # roi = (x, y, w, h)
    x, y, w, h = roi
    print(f"ROI ditemukan: top={y}, left={x}, width={w}, height={h}")
    print("Salin nilai ini ke script utama:")
    print(f'ROI = {{"top": {y}, "left": {x}, "width": {w}, "height": {h}}}')

if __name__ == "__main__":
    find_roi()