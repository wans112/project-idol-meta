#include <Keyboard.h>

void setup() {
  // Buka koneksi serial untuk berkomunikasi dengan PC.
  // Kecepatan 9600 bps sudah cukup.
  Serial.begin(9600);
  
  // Mulai fungsionalitas Keyboard.
  Keyboard.begin();
}

void loop() {
  // Periksa apakah ada data yang masuk dari PC.
  if (Serial.available() > 0) {
    // Baca karakter yang masuk.
    char command = Serial.read();
    
    if (command == 's') {
      // Kirim pemicu spasi
      Keyboard.press(' ');
      delay(50);
      Keyboard.releaseAll();
    }
  }
}