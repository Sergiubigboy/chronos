// LD2410C test: prints what the radar sees 3 times a second and shows it on the board's RGB LED.
//   green = you move   blue = you sit still   dim red = nobody   blinking purple = no data from the sensor
// Wiring: sensor VCC -> 5V, GND -> GND, TX -> GPIO 40, RX -> GPIO 39 (OUT -> GPIO 42, optional).
// No library: the frame parser is below, so any LD2410/LD2410B/LD2410C firmware works.
#include <Arduino.h>

#define PIN_RX 40     // ESP RX <- sensor TX
#define PIN_TX 39     // ESP TX -> sensor RX
#define PIN_OUT 42
static const uint8_t LED_PINS[] = {48, 38};   // the RGB LED is on 48 (DevKitC v1.0) or 38 (v1.1)

static uint8_t buf[96];
static int pos = 0, need = 0;
static uint32_t frames = 0, bytes = 0, lastFrame = 0;
static uint8_t state = 0, movE = 0, statE = 0;
static uint16_t movD = 0, statD = 0, detD = 0;
static uint8_t gatesMov[9], gatesStat[9];
static bool eng = false;
static long baud = 256000;

static void led(uint8_t r, uint8_t g, uint8_t b) {
  for (uint8_t p : LED_PINS) neopixelWrite(p, r, g, b);
}

static void command(uint16_t cmd, const uint8_t *val, uint8_t n) {
  uint8_t f[20] = {0xFD, 0xFC, 0xFB, 0xFA, (uint8_t)(2 + n), 0, (uint8_t)(cmd & 0xFF), (uint8_t)(cmd >> 8)};
  memcpy(f + 8, val, n);
  uint8_t tail[4] = {0x04, 0x03, 0x02, 0x01};
  memcpy(f + 8 + n, tail, 4);
  Serial1.write(f, 12 + n);
  delay(120);
}

static void engineeringOn() {   // per-gate energies: shows how far away the radar "sees" something
  uint8_t on[2] = {0x01, 0x00};
  command(0x00FF, on, 2);     // enter config
  command(0x0062, nullptr, 0);// engineering mode
  command(0x00FE, nullptr, 0);// leave config
}

static void parse(const uint8_t *d, int len) {
  if (len < 13 || d[1] != 0xAA) return;
  eng = d[0] == 0x01;
  state = d[2];
  movD = d[3] | d[4] << 8; movE = d[5];
  statD = d[6] | d[7] << 8; statE = d[8];
  detD = d[9] | d[10] << 8;
  if (eng && len >= 13 + 18) {
    uint8_t nm = d[11], ns = d[12];
    for (int i = 0; i < 9; i++) gatesMov[i] = i <= nm ? d[13 + i] : 0;
    for (int i = 0; i < 9; i++) gatesStat[i] = i <= ns ? d[14 + nm + i] : 0;
  }
  frames++;
  lastFrame = millis();
}

static void feed(uint8_t c) {
  bytes++;
  static const uint8_t H[4] = {0xF4, 0xF3, 0xF2, 0xF1};
  if (pos < 4) { if (c == H[pos]) buf[pos++] = c; else pos = (c == 0xF4) ? 1 : 0; return; }
  buf[pos++] = c;
  if (pos == 6) { need = 6 + (buf[4] | buf[5] << 8) + 4; if (need > (int)sizeof(buf)) { pos = 0; } return; }
  if (pos >= 6 && pos == need) {
    if (buf[need - 4] == 0xF8 && buf[need - 1] == 0xF5) parse(buf + 6, need - 10);
    pos = 0;
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_OUT, INPUT);
  led(0, 0, 0);
  delay(1500);
  Serial1.begin(baud, SERIAL_8N1, PIN_RX, PIN_TX);
  delay(300);
  engineeringOn();
  Serial.println("\nLD2410C test. Verde = te misti, albastru = stai nemiscat, rosu = nimeni, mov = senzorul nu raspunde");
}

void loop() {
  while (Serial1.available()) feed(Serial1.read());
  static uint32_t lastPrint = 0, lastBaudTry = 0;
  uint32_t now = millis();
  bool alive = now - lastFrame < 1500;
  if (!alive && now - lastBaudTry > 4000 && now > 4000) {   // try the other speed some modules ship with
    lastBaudTry = now;
    baud = baud == 256000 ? 115200 : 256000;
    Serial1.updateBaudRate(baud);
    if (baud == 256000) engineeringOn();
  }
  if (alive) {
    if (state & 1) led(0, 60, 0);
    else if (state & 2) led(0, 0, 60);
    else led(8, 0, 0);
  } else led((now / 300) % 2 ? 40 : 0, 0, (now / 300) % 2 ? 40 : 0);

  if (now - lastPrint < 330) return;
  lastPrint = now;
  char line[220];
  if (!alive) {
    snprintf(line, sizeof line, "%7.1fs  FARA DATE de la senzor (bytes primiti: %lu, baud %ld, OUT=%d) - verifica TX/RX inversate si 5V",
             now / 1000.0, (unsigned long)bytes, baud, digitalRead(PIN_OUT));
    Serial.println(line);
    return;
  }
  const char *who = state == 0 ? "NIMENI " : state == 1 ? "MISCARE" : state == 2 ? "STATIC " : "AMBELE ";
  int n = snprintf(line, sizeof line, "%7.1fs  %s  miscare %4.2fm e%3u | static %4.2fm e%3u | dist %4.2fm | OUT=%d",
                   now / 1000.0, who, movD / 100.0, movE, statD / 100.0, statE, detD / 100.0, digitalRead(PIN_OUT));
  if (eng) {
    n += snprintf(line + n, sizeof line - n, " | porti(0.75m) M:");
    for (int i = 0; i < 9 && n < 200; i++) n += snprintf(line + n, sizeof line - n, "%c", gatesMov[i] > 40 ? '0' + i : '.');
    n += snprintf(line + n, sizeof line - n, " S:");
    for (int i = 0; i < 9 && n < 215; i++) n += snprintf(line + n, sizeof line - n, "%c", gatesStat[i] > 40 ? '0' + i : '.');
  }
  Serial.println(line);
}
