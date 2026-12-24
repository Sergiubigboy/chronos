// Kairo desk panel – ESP32-S3.
// Draws the round voice screen (graphics only, no words) and the 2.4" landscape menu screen with its three
// soft-key labels, drives the RGBW LEDs and the sleep button's ring, and reports buttons, encoder, the sleep
// button, slider, touch and presence to the Pi as JSON lines over USB.
// It decides nothing: the Pi (app.desk + Kairo) says what to show. Protocol: see README.md.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <Adafruit_NeoPixel.h>
#include <Preferences.h>
#include <vector>
#include <ld2410.h>
#define LGFX_USE_V1
#include <LovyanGFX.hpp>

#include "config.h"
#include "fonts_vlw.h"

static const char *FW = "desk-2.1";

// ── palette: black, white, one accent. Cheap TN panels turn mid-greys muddy, so there are few of them ──
static uint16_t rgb(uint8_t r, uint8_t g, uint8_t b) { return lgfx::color565(r, g, b); }
static const uint16_t C_BG = 0x0000;
static const uint16_t C_TEXT = lgfx::color565(246, 245, 241);
static const uint16_t C_SOFT = lgfx::color565(196, 195, 190);
static const uint16_t C_DIM = lgfx::color565(128, 127, 122);
static const uint16_t C_TRACK = lgfx::color565(34, 34, 33);
static const uint16_t C_ACCENT = lgfx::color565(74, 222, 128);
static const uint16_t C_WARM = lgfx::color565(255, 168, 64);
static const uint16_t C_BAD = lgfx::color565(255, 84, 72);

// ── the two screens on one SPI bus ────────────────────────────────
class RoundLCD : public lgfx::LGFX_Device {
  lgfx::Panel_GC9A01 panel;
  lgfx::Bus_SPI bus;
  lgfx::Light_PWM light;

 public:
  RoundLCD() {
    auto b = bus.config();
    b.spi_host = SPI2_HOST; b.spi_mode = 0; b.freq_write = 40000000; b.freq_read = 16000000;
    b.spi_3wire = false; b.use_lock = true; b.dma_channel = SPI_DMA_CH_AUTO;
    b.pin_sclk = PIN_SCK; b.pin_mosi = PIN_MOSI; b.pin_miso = PIN_MISO; b.pin_dc = PIN_DC;
    bus.config(b);
    panel.setBus(&bus);
    auto p = panel.config();
    p.pin_cs = PIN_CS_ROUND; p.pin_rst = -1; p.pin_busy = -1;
    p.panel_width = 240; p.panel_height = 240; p.invert = true; p.readable = false; p.bus_shared = true;
    panel.config(p);
    auto l = light.config();
    l.pin_bl = PIN_BL_ROUND; l.invert = false; l.freq = 12000; l.pwm_channel = 6;
    light.config(l);
    panel.setLight(&light);
    setPanel(&panel);
  }
};

class MenuLCD : public lgfx::LGFX_Device {
  lgfx::Panel_ILI9341 panel;
  lgfx::Bus_SPI bus;
  lgfx::Light_PWM light;
  lgfx::Touch_XPT2046 touch;

 public:
  MenuLCD() {
    auto b = bus.config();
    b.spi_host = SPI2_HOST; b.spi_mode = 0; b.freq_write = 40000000; b.freq_read = 16000000;
    b.spi_3wire = false; b.use_lock = true; b.dma_channel = SPI_DMA_CH_AUTO;
    b.pin_sclk = PIN_SCK; b.pin_mosi = PIN_MOSI; b.pin_miso = PIN_MISO; b.pin_dc = PIN_DC;
    bus.config(b);
    panel.setBus(&bus);
    auto p = panel.config();
    p.pin_cs = PIN_CS_MENU; p.pin_rst = -1; p.pin_busy = -1;
    p.panel_width = 240; p.panel_height = 320; p.invert = false;  // native portrait; MENU_ROTATION turns it
    p.readable = false; p.bus_shared = true;
    panel.config(p);
    auto l = light.config();
    l.pin_bl = PIN_BL_MENU; l.invert = false; l.freq = 12000; l.pwm_channel = 7;
    light.config(l);
    panel.setLight(&light);
    auto t = touch.config();
    t.x_min = 300; t.x_max = 3900; t.y_min = 200; t.y_max = 3700;  // refined by the calibration (hold button 3 at boot)
    t.pin_int = -1; t.bus_shared = true; t.offset_rotation = 0;
    t.spi_host = SPI2_HOST; t.freq = 1000000;
    t.pin_sclk = PIN_SCK; t.pin_mosi = PIN_MOSI; t.pin_miso = PIN_MISO; t.pin_cs = PIN_CS_TOUCH;
    touch.config(t);
    panel.setTouch(&touch);
    setPanel(&panel);
  }
};

static RoundLCD round_;
static MenuLCD menu_;
static LGFX_Sprite face(&round_);
static LGFX_Sprite strip(&menu_);
static Adafruit_NeoPixel leds(LED_COUNT, PIN_LEDS, NEO_GRBW + NEO_KHZ800);
static ld2410 radar;
static Preferences nvs;

// anti-aliased fonts (VLW in flash); each sprite keeps the last one it loaded
static const uint8_t *stripFont = nullptr, *faceFont = nullptr;
static void useFont(LGFX_Sprite &s, const uint8_t *f) {
  const uint8_t *&cur = (&s == &face) ? faceFont : stripFont;
  if (cur == f) return;
  s.loadFont(f);
  cur = f;
}

// ── state from the Pi ─────────────────────────────────────────────
static String voiceState = "idle";
static float levelTarget = 0, level = 0;
static String ledMode = "idle", ledModeAfterAlert = "idle";
static uint32_t alertUntil = 0;
static String ringMode = "on";
static String clockHM = "--:--", clockDate = "";
static String menuTitle = "", sliderKind = "kairo";
static std::vector<String> menuItems;
static String keys[3] = {"", "", ""};
static bool hasCard = false;
static String cardK, cardT, cardS;
static int menuSel = 0, menuFirst = 0;
static bool menuBack = false, menuDirty = true, topDirty = true;
static int nextMin = -1;
static uint32_t nextAt = 0;               // millis() when nextMin was received
static uint32_t kTimerEnd = 0, kTimerTotal = 0;
static String toast = "";
static uint32_t toastUntil = 0, sliderShowUntil = 0;
static bool forcedOff = false;
static bool linked = false;
static uint32_t lastRx = 0;

// ── state of the inputs ───────────────────────────────────────────
static bool here = true, hereRaw = true;
static uint32_t hereLastSeen = 0, awaySince = 0, lastPresenceTx = 0;
static uint16_t hereCm = 0;
static bool screensOn = true;
static bool asleep = false;               // the latching metal button
static bool sleepBtn = false;             // where that button physically is; Kairo can also be put to sleep from the phone
static uint32_t peekUntil = 0;            // asleep or away: the screens are lit for a moment
static float slider = -1;

// ── output ────────────────────────────────────────────────────────
static void send(JsonDocument &d) {
  serializeJson(d, Serial);
  Serial.write('\n');
}

static void sendHello() {
  JsonDocument d;
  d["t"] = "hello"; d["fw"] = FW; d["focus"] = asleep; d["here"] = here; d["leds"] = LED_COUNT;
  if (slider >= 0) d["slider"] = slider;
  send(d);
}

// ── buttons ───────────────────────────────────────────────────────
struct Button {
  uint8_t pin; const char *type; int id;
  bool down, longSent; uint32_t since, changed;   // longSent also swallows a press that only lit the screens
};
static Button buttons[] = {{PIN_BTN1, "btn", 1, false, false, 0, 0}, {PIN_BTN2, "btn", 2, false, false, 0, 0},
                          {PIN_BTN3, "btn", 3, false, false, 0, 0}, {PIN_ENC_SW, "enc_btn", 0, false, false, 0, 0}};

static void sendButton(const Button &b, const char *ev) {
  JsonDocument d;
  d["t"] = b.type; if (b.id) d["id"] = b.id; d["ev"] = ev;
  send(d);
}

static void wake();

static void pollButtons() {
  uint32_t now = millis();
  for (auto &b : buttons) {
    bool pressed = digitalRead(b.pin) == LOW;
    if (pressed != b.down && now - b.changed > 25) {
      b.changed = now;
      b.down = pressed;
      if (pressed) { b.since = now; b.longSent = !screensOn; wake(); }   // in the dark a press only lights the screens
      else if (!b.longSent) sendButton(b, "short");
    }
    if (b.down && !b.longSent && now - b.since > LONG_PRESS_MS) { b.longSent = true; sendButton(b, "long"); }
  }
}

// ── encoder (interrupt, quadrature table) ─────────────────────────
static volatile int32_t encCount = 0;
static volatile uint8_t encAB = 0;
static const int8_t QDEC[16] = {0, -1, 1, 0, 1, 0, 0, -1, -1, 0, 0, 1, 0, 1, -1, 0};
static void IRAM_ATTR encIsr() {
  encAB = ((encAB << 2) | (digitalRead(PIN_ENC_A) << 1) | digitalRead(PIN_ENC_B)) & 0x0F;
  encCount += QDEC[encAB];
}
static uint32_t lastEncTx = 0;
static void pollEncoder() {
  if (millis() - lastEncTx < 30) return;
  noInterrupts();
  int32_t c = encCount;
  int32_t det = c / ENC_STEPS;
  encCount -= det * ENC_STEPS;
  interrupts();
  if (!det) return;
  lastEncTx = millis();
  bool wasDark = !screensOn;
  wake();
  if (wasDark) return;
  // move the highlight at once (the Pi confirms with the next menu message)
  if (!menuItems.empty()) {
    int n = menuItems.size();
    menuSel = ((menuSel + det) % n + n) % n;
    menuDirty = true;
  }
  JsonDocument d;
  d["t"] = "enc"; d["d"] = det;
  send(d);
}

// ── sleep button, slider ──────────────────────────────────────────
static uint32_t focusChanged = 0;
static void pollSleepButton() {
  bool on = digitalRead(PIN_FOCUS) == LOW;
  if (on != sleepBtn && millis() - focusChanged > 60) {
    focusChanged = millis();
    sleepBtn = on;
    asleep = on;                  // dark at once, without waiting for the Pi
    peekUntil = 0;
    if (!on) wake();
    JsonDocument d;
    d["t"] = "focus"; d["on"] = on;
    send(d);
  }
}

static float sliderEma = -1;
static uint32_t lastSliderRead = 0;
static void pollSlider() {
  if (millis() - lastSliderRead < 40) return;
  lastSliderRead = millis();
  float v = analogRead(PIN_SLIDER) / 4095.0f;
  if (SLIDER_INVERT) v = 1 - v;
  sliderEma = sliderEma < 0 ? v : sliderEma * 0.8f + v * 0.2f;
  float r = roundf(sliderEma * 50) / 50;  // 2 % steps
  // the value must leave its step by a clear margin, or a noisy pot between two steps would keep reporting
  if (slider < 0 || (fabsf(sliderEma - slider) > 0.016f && r != slider)) {
    bool first = slider < 0;
    slider = r;
    if (!first) {
      wake();
      sliderShowUntil = millis() + 1500;
      topDirty = true;
      JsonDocument d;
      d["t"] = "slider"; d["v"] = slider;
      send(d);
    }
  }
}

// ── presence (LD2410C) ────────────────────────────────────────────
static void setScreens(bool on);

static void pollPresence() {
  radar.read();
  bool uartOk = radar.isConnected();
  bool seen = uartOk ? radar.presenceDetected() : digitalRead(PIN_RADAR_OUT) == HIGH;
  uint32_t now = millis();
  if (seen) {
    hereLastSeen = now;
    if (uartOk) hereCm = radar.movingTargetDetected() ? radar.movingTargetDistance() : radar.stationaryTargetDistance();
  }
  bool nowHere = now - hereLastSeen < 8000;  // the sensor already holds presence; this smooths gaps
  if (nowHere != hereRaw) {
    hereRaw = nowHere;
    if (!nowHere) awaySince = now;
  }
  bool changed = false;
  if (hereRaw && !here) { here = true; changed = true; }
  if (!hereRaw && here && now - awaySince > 15000) { here = false; changed = true; }
  if (changed || now - lastPresenceTx > 30000) {
    lastPresenceTx = now;
    JsonDocument d;
    d["t"] = "presence"; d["here"] = here; if (here && hereCm) d["cm"] = hereCm;
    send(d);
  }
  bool shouldBeOn;
  if (forcedOff) shouldBeOn = false;
  else if (now < peekUntil) shouldBeOn = true;
  else if (asleep) shouldBeOn = false;
  else shouldBeOn = here || now - awaySince < SCREEN_OFF_S * 1000UL;
  if (shouldBeOn != screensOn) setScreens(shouldBeOn);
}

// news from Kairo lights the screens without pretending that you are at the desk; asleep, nothing does
static void lightUp() {
  if (!asleep) peekUntil = millis() + PEEK_S * 1000UL;
}

// you touched something
static void wake() {
  forcedOff = false;
  if (asleep) { peekUntil = millis() + PEEK_S * 1000UL; return; }
  hereLastSeen = millis();
}

// ── LEDs ──────────────────────────────────────────────────────────
static uint32_t rgbw(float r, float g, float b, float w) {
  return leds.Color((uint8_t)r, (uint8_t)g, (uint8_t)b, (uint8_t)w);
}

static void drawLeds() {
  static uint32_t last = 0;
  uint32_t now = millis();
  if (now - last < 20) return;
  last = now;
  String mode = ledMode;
  if (alertUntil && now > alertUntil) { alertUntil = 0; ledMode = mode = ledModeAfterAlert; }
  if (!screensOn || asleep) mode = "off";
  float t = now / 1000.0f;
  for (int i = 0; i < LED_COUNT; i++) {
    uint32_t c = 0;
    if (mode == "idle") c = rgbw(0, 0, 0, 8);
    else if (mode == "listening") {
      float k = 0.25f + 0.75f * level;
      c = rgbw(0, 170 * k, 60 * k, 10 * k);
    } else if (mode == "thinking") {
      float pos = fmodf(t * 8, LED_COUNT);
      float dist = fabsf(i - pos);
      dist = fminf(dist, LED_COUNT - dist);
      float k = fmaxf(0, 1 - dist / 4);
      c = rgbw(0, 0, 0, 6 + 120 * k * k);
    } else if (mode == "speaking") {
      float k = 0.15f + 0.85f * level;
      c = rgbw(0, 0, 0, 20 + 140 * k);
    } else if (mode == "alert") {
      float k = 0.5f + 0.5f * sinf(t * 6.28f * 1.2f);
      c = rgbw(255 * k, 90 * k, 0, 0);
    }
    leds.setPixelColor(i, c);
  }
  leds.show();
}

// ── ring LED on the sleep button: lit while awake, dark while asleep ──
static void ringWrite(uint8_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_RING, duty);
#else
  ledcWrite(5, duty);
#endif
}
static void drawRing() {
  uint8_t duty = 0;
  if (!screensOn || asleep) duty = 0;
  else if (ringMode == "on") duty = 60;
  else if (ringMode == "breathe") duty = 20 + 120 * (0.5f + 0.5f * sinf(millis() / 600.0f));
  ringWrite(duty);
}

// ── screens ───────────────────────────────────────────────────────
static void setScreens(bool on) {
  screensOn = on;
  round_.setBrightness(on ? 170 : 0);
  menu_.setBrightness(on ? 210 : 0);
  if (on) { menuDirty = true; topDirty = true; }
}

static uint16_t mix(uint16_t c, float k) {   // c faded toward black by k (0 = black, 1 = c)
  k = constrain(k, 0.0f, 1.0f);
  uint8_t r = ((c >> 11) & 0x1F) * 255 / 31, g = ((c >> 5) & 0x3F) * 255 / 63, b = (c & 0x1F) * 255 / 31;
  return rgb(r * k, g * k, b * k);
}

static String fit(LGFX_Sprite &s, const String &text, int maxW) {
  if (s.textWidth(text) <= maxW) return text;
  String t = text;
  while (t.length() > 1 && s.textWidth(t + "…") > maxW) {
    int i = t.length() - 1;               // drop one UTF-8 character
    while (i > 0 && (t[i] & 0xC0) == 0x80) i--;
    t.remove(i);
  }
  t.trim();
  return t + "…";
}

// ── the round screen: states as shapes, never words ───────────────
// idle: the time, a quiet ring that fills as the next plan comes closer, an amber arc for a running timer
// listening: a green living blob that swells with your voice
// thinking: a white comet circling
// speaking: a white orb breathing with Kairo's voice, ripples going out
// asleep: dark
static void blob(int cx, int cy, float r, float t, uint16_t col) {
  const int N = 72;
  float px = 0, py = 0, fx = 0, fy = 0;
  for (int i = 0; i <= N; i++) {
    float a = i * 2 * PI / N;
    float rr = r * (1 + 0.055f * sinf(3 * a + t * 1.9f) + 0.04f * sinf(5 * a - t * 2.7f) + 0.025f * sinf(2 * a + t * 0.8f));
    float x = cx + cosf(a) * rr, y = cy + sinf(a) * rr;
    if (i) face.fillTriangle(cx, cy, px, py, x, y, col);
    else { fx = x; fy = y; }
    px = x; py = y;
  }
  (void)fx; (void)fy;
}

static uint32_t lastFace = 0;
static void drawFace() {
  uint32_t now = millis();
  if (!screensOn) return;
  bool animating = voiceState == "listening" || voiceState == "thinking" || voiceState == "speaking" || alertUntil;
  if (now - lastFace < (animating ? 33u : 1000u)) return;
  lastFace = now;
  level += (levelTarget - level) * 0.3f;
  float t = now / 1000.0f;
  const int cx = 120, cy = 120;
  face.fillScreen(C_BG);

  if (voiceState == "listening") {
    float r = 38 + level * 34 + 2.5f * sinf(t * 2.2f);
    for (int k = 4; k >= 1; k--) face.fillCircle(cx, cy, r + k * 9, mix(C_ACCENT, 0.05f + 0.05f * (4 - k) + level * 0.06f));
    blob(cx, cy, r, t, C_ACCENT);
  } else if (voiceState == "thinking") {
    float head = fmodf(t * 210 + 40 * sinf(t * 1.3f), 360);
    face.fillArc(cx, cy, 96, 94, 0, 360, C_TRACK);
    for (int i = 0; i < 30; i++) {                     // the tail, fading behind the head
      float a0 = head - (i + 1) * 5, a1 = head - i * 5;
      face.fillArc(cx, cy, 98, 92, a0, a1, mix(C_TEXT, 1 - i / 30.0f));
    }
    float hx = cx + cosf(head * DEG_TO_RAD) * 95, hy = cy + sinf(head * DEG_TO_RAD) * 95;
    face.fillCircle(hx, hy, 5, C_TEXT);
    face.fillCircle(cx, cy, 6 + 2 * sinf(t * 3), mix(C_TEXT, 0.5f));
  } else if (voiceState == "speaking") {
    float r = 34 + level * 26;
    for (int k = 0; k < 3; k++) {                       // ripples going out
      float p = fmodf(t * 0.7f + k / 3.0f, 1.0f);
      float rr = r + 8 + p * (112 - r - 8);
      face.fillArc(cx, cy, rr, rr - 2, 0, 360, mix(C_TEXT, (1 - p) * (0.25f + 0.5f * level)));
    }
    for (int k = 3; k >= 1; k--) face.fillCircle(cx, cy, r + k * 6, mix(C_TEXT, 0.06f * (4 - k)));
    blob(cx, cy, r, t * 1.6f, C_TEXT);
  } else {
    // idle: the outer ring is the hour ahead; it fills as the next plan comes closer
    face.fillArc(cx, cy, 116, 113, 0, 360, C_TRACK);
    int mins = nextMin < 0 ? -1 : nextMin - (int)((now - nextAt) / 60000);
    if (mins >= 0 && mins <= 60) {
      float sweep = (60 - mins) * 6.0f;
      uint16_t col = mins <= 5 ? C_ACCENT : C_SOFT;
      if (sweep > 0.5f) face.fillArc(cx, cy, 116, 113, -90, -90 + sweep, col);
      float a = (-90 + sweep) * DEG_TO_RAD;
      face.fillCircle(cx + cosf(a) * 114.5f, cy + sinf(a) * 114.5f, 4, col);
    }
    if (kTimerEnd) {                                   // a running timer: amber arc, shrinking
      float left = kTimerEnd > now ? (kTimerEnd - now) / (float)kTimerTotal : 0;
      face.fillArc(cx, cy, 107, 105, 0, 360, mix(C_WARM, 0.15f));
      if (left > 0) face.fillArc(cx, cy, 107, 105, -90, -90 + 360 * left, C_WARM);
    }
    useFont(face, F_CLOCK);
    face.setTextColor(C_TEXT); face.setTextDatum(middle_center);
    face.drawString(clockHM, cx, cy + 2);
    if (!linked) face.fillCircle(cx, cy + 52, 4, C_BAD);   // no Pi: a small red dot, nothing else
  }
  if (alertUntil) {
    float k = 0.5f + 0.5f * sinf(t * 6.28f * 1.2f);
    face.fillArc(cx, cy, 119, 119 - (int)(4 + 8 * k), 0, 360, mix(C_WARM, 0.5f + 0.5f * k));
  }
  face.pushSprite(0, 0);
}

// ── the menu screen: 320×240, black, white, one accent ────────────
static const int W = 320, TOP_H = 30, KEYS_Y = 206, KEYS_H = 240 - KEYS_Y;
static const int CARD_W = 184;                       // home: the next plan on the left, the menu on the right
static int listX() { return hasCard ? CARD_W : 0; }
static int listW() { return W - listX(); }
static int rowH() { return hasCard ? 29 : 35; }
static int visibleRows() { return (KEYS_Y - TOP_H) / rowH(); }

static void drawTop() {
  strip.createSprite(W, TOP_H);
  strip.fillScreen(C_BG);
  bool sliding = sliderShowUntil && millis() < sliderShowUntil;
  if (sliding && slider >= 0) {
    // the slider moved: a level bar, with a small sign of what it controls
    int x0 = 40, x1 = W - 16, y = TOP_H / 2;
    if (sliderKind == "lights") {
      strip.drawCircle(20, y - 1, 6, C_TEXT); strip.drawFastHLine(17, y + 8, 7, C_TEXT);
    } else {
      strip.fillRect(13, y - 3, 4, 6, C_TEXT); strip.fillTriangle(17, y - 3, 23, y - 8, 23, y + 8, C_TEXT);
      strip.fillTriangle(17, y + 3, 17, y - 3, 23, y + 8, C_TEXT);
      if (sliderKind == "speaker") strip.drawArc(24, y, 9, 8, -45, 45, C_TEXT);
    }
    strip.fillRoundRect(x0, y - 2, x1 - x0, 4, 2, C_TRACK);
    strip.fillRoundRect(x0, y - 2, max(4, (int)((x1 - x0) * slider)), 4, 2, C_TEXT);
  } else {
    useFont(strip, F_KEY);
    strip.setTextDatum(middle_left);
    int x = 14;
    if (menuBack) {                                      // a thin chevron
      strip.drawLine(19, TOP_H / 2 - 5, 14, TOP_H / 2, C_DIM); strip.drawLine(14, TOP_H / 2, 19, TOP_H / 2 + 5, C_DIM);
      x = 28;
    }
    strip.setTextColor(C_DIM);
    strip.drawString(fit(strip, menuTitle.length() ? menuTitle : clockDate, 200), x, TOP_H / 2 + 1);
    // right: a running timer's minutes, and a red dot when the Pi is silent
    int rx = W - 14;
    if (!linked) { strip.fillCircle(rx - 3, TOP_H / 2, 3, C_BAD); rx -= 14; }
    if (kTimerEnd && kTimerEnd > millis()) {
      uint32_t s = (kTimerEnd - millis()) / 1000;
      char buf[12]; snprintf(buf, sizeof buf, "%lu:%02lu", (unsigned long)(s / 60), (unsigned long)(s % 60));
      strip.setTextDatum(middle_right); strip.setTextColor(C_WARM);
      strip.drawString(buf, rx, TOP_H / 2 + 1);
    }
  }
  strip.pushSprite(0, 0);
  strip.deleteSprite();
}

static int wrap(const String &text, int maxW, String *lines, int maxLines) {
  int n = 0;
  String rest = text;
  rest.trim();
  while (rest.length() && n < maxLines) {
    if (n == maxLines - 1 || strip.textWidth(rest) <= maxW) { lines[n++] = fit(strip, rest, maxW); break; }
    int cut = rest.length();
    while (cut > 0 && strip.textWidth(rest.substring(0, cut)) > maxW) {
      int sp = rest.lastIndexOf(' ', cut - 1);
      cut = sp > 0 ? sp : 0;
    }
    if (cut <= 0) { lines[n++] = fit(strip, rest, maxW); break; }
    lines[n++] = rest.substring(0, cut);
    rest = rest.substring(cut + 1);
  }
  return n;
}

static void drawCard() {
  int h = KEYS_Y - TOP_H;
  strip.createSprite(CARD_W, h);
  strip.fillScreen(C_BG);
  const int x = 14;
  bool now = cardK == "acum";
  if (cardK.length()) {
    useFont(strip, F_KEY);
    strip.setTextDatum(top_left);
    if (now) { strip.fillCircle(x + 3, 15, 3, C_ACCENT); strip.setTextColor(C_ACCENT); strip.drawString(cardK, x + 12, 8); }
    else { strip.setTextColor(C_DIM); strip.drawString(cardK, x, 8); }
  }
  useFont(strip, F_CARD);
  strip.setTextColor(cardK.length() ? C_TEXT : C_DIM);
  strip.setTextDatum(top_left);
  String lines[4];
  int n = wrap(cardT, CARD_W - x - 8, lines, 4);
  for (int i = 0; i < n; i++) strip.drawString(lines[i], x, 32 + i * 27);
  if (cardS.length()) {
    useFont(strip, F_KEY);
    strip.setTextColor(C_DIM);
    strip.drawString(fit(strip, cardS, CARD_W - x - 8), x, 40 + n * 27);
  }
  strip.pushSprite(0, TOP_H);
  strip.deleteSprite();
}

static void drawList() {
  int n = menuItems.size(), vis = visibleRows(), rh = rowH(), x0 = listX(), w = listW();
  menuFirst = constrain(menuSel - vis / 2, 0, max(0, n - vis));
  int top = TOP_H + (KEYS_Y - TOP_H - vis * rh) / 2;
  menu_.fillRect(x0, TOP_H, w, top - TOP_H, C_BG);
  strip.createSprite(w, rh);
  for (int k = 0; k < vis; k++) {
    int i = menuFirst + k;
    strip.fillScreen(C_BG);
    if (i < n) {
      bool sel = i == menuSel;
      int padL = hasCard ? 4 : 10;
      if (sel) strip.fillRoundRect(padL, 2, w - padL - 10, rh - 4, (rh - 4) / 2, C_TEXT);   // the selection: a white pill
      useFont(strip, sel ? F_ROW_B : F_ROW);
      strip.setTextColor(sel ? C_BG : C_SOFT);
      strip.setTextDatum(middle_left);
      strip.drawString(fit(strip, menuItems[i], w - padL - 34), padL + 13, rh / 2 + 1);
    }
    strip.pushSprite(x0, top + k * rh);
  }
  strip.deleteSprite();
  menu_.fillRect(x0, top + vis * rh, w, KEYS_Y - top - vis * rh, C_BG);
  if (n > vis) {                                       // a hairline scroll mark on the right edge
    int trackH = vis * rh - 8, hh = max(12, trackH * vis / n);
    int y = top + 4 + (trackH - hh) * menuFirst / max(1, n - vis);
    menu_.fillRect(W - 3, top, 2, vis * rh, C_BG);
    menu_.fillRoundRect(W - 3, y, 2, hh, 1, C_DIM);
  }
}

static void drawKeys() {
  strip.createSprite(W, KEYS_H);
  strip.fillScreen(C_BG);
  useFont(strip, F_KEY);
  strip.setTextDatum(middle_center);
  for (int i = 0; i < 3; i++) {
    if (!keys[i].length()) continue;
    int cx = W / 6 + i * W / 3;
    strip.fillRoundRect(cx - 9, 3, 18, 3, 1, C_DIM);     // a key-cap tick, right above the real button
    strip.setTextColor(C_TEXT);
    strip.drawString(fit(strip, keys[i], W / 3 - 12), cx, KEYS_H / 2 + 4);
  }
  strip.pushSprite(0, KEYS_Y);
  strip.deleteSprite();
}

static void drawToast() {
  const int h = 50, y = KEYS_Y - h - 6;
  strip.createSprite(W - 16, h);
  strip.fillScreen(C_BG);
  strip.fillRoundRect(0, 0, W - 16, h, 12, C_TEXT);
  useFont(strip, F_KEY);
  strip.setTextColor(C_BG);
  strip.setTextDatum(middle_left);
  String lines[2];
  int n = wrap(toast, W - 16 - 28, lines, 2);
  if (n == 1) strip.drawString(lines[0], 14, h / 2 + 1);
  else { strip.drawString(lines[0], 14, h / 2 - 8); strip.drawString(lines[1], 14, h / 2 + 10); }
  strip.pushSprite(8, y);
  strip.deleteSprite();
}

static void drawMenu() {
  if (!screensOn) return;
  bool toastActive = toastUntil && millis() < toastUntil;
  if (!toastActive && toastUntil) { toastUntil = 0; menuDirty = true; }
  if (sliderShowUntil && millis() > sliderShowUntil) { sliderShowUntil = 0; topDirty = true; }
  static uint32_t lastTop = 0;
  if (kTimerEnd && millis() - lastTop > 1000) topDirty = true;
  if (topDirty || menuDirty) { topDirty = false; lastTop = millis(); drawTop(); }
  if (!menuDirty) return;
  menuDirty = false;
  if (hasCard) drawCard();
  drawList();
  drawKeys();
  if (toastActive) drawToast();
}

// ── touch ─────────────────────────────────────────────────────────
static bool touching = false;
static uint32_t lastTouchPoll = 0;
static void pollTouch() {
  if (millis() - lastTouchPoll < 30) return;
  lastTouchPoll = millis();
  lgfx::touch_point_t tp;
  bool now = menu_.getTouch(&tp) > 0;
  if (now && !touching) {
    bool wasDark = !screensOn;
    wake();
    touching = now;
    if (wasDark) return;                                 // the first touch only lights the screen
    JsonDocument d;
    d["t"] = "tap";
    int vis = visibleRows(), rh = rowH();
    int top = TOP_H + (KEYS_Y - TOP_H - vis * rh) / 2;
    if (tp.y < TOP_H) {
      if (!menuBack) return;
      d["back"] = true;
    } else if (tp.y >= KEYS_Y) {
      int k = constrain(tp.x * 3 / W, 0, 2);
      if (!keys[k].length()) return;
      d["key"] = k;
    } else if (tp.x >= listX() && tp.y >= top && tp.y < top + vis * rh) {
      int i = menuFirst + (tp.y - top) / rh;
      if (i >= (int)menuItems.size()) return;
      menuSel = i; menuDirty = true;
      d["i"] = i;
    } else return;
    send(d);
  }
  touching = now;
}

static void calibrateTouch() {
  menu_.fillScreen(C_BG);
  menu_.setTextColor(C_TEXT);
  menu_.setTextDatum(middle_center);
  menu_.loadFont(F_ROW);
  menu_.drawString("Atinge colțurile", W / 2, 120);
  menu_.unloadFont();
  uint16_t cal[8];
  menu_.calibrateTouch(cal, C_ACCENT, C_BG, 14);
  nvs.putBytes("touch2", cal, sizeof(cal));
  menu_.fillScreen(C_BG);
}

// ── messages from the Pi ──────────────────────────────────────────
static void handle(JsonDocument &d) {
  String t = d["t"] | "";
  if (!linked) { topDirty = true; lastFace = 0; }
  linked = true;
  lastRx = millis();
  if (t == "hi") sendHello();
  else if (t == "voice") {
    String s = d["state"] | "idle";
    levelTarget = d["level"] | 0.0f;
    if (s == "sleep" || s == "muted") s = "idle";
    if (s != voiceState) { voiceState = s; lastFace = 0; }
  } else if (t == "led") {
    String m = d["mode"] | "idle";
    if (m == "alert") { if (!alertUntil) ledModeAfterAlert = ledMode; alertUntil = millis() + 5000; ledMode = "alert"; lightUp(); }
    else if (alertUntil) ledModeAfterAlert = m;
    else ledMode = m;
  } else if (t == "ring") ringMode = d["mode"] | "off";
  else if (t == "sleep") {
    asleep = d["on"] | false;
    peekUntil = 0;
    if (!asleep) wake();
  } else if (t == "clock") {
    String hm = d["hm"] | clockHM.c_str();
    if (hm != clockHM) lastFace = 0;
    clockHM = hm;
    clockDate = d["date"] | clockDate.c_str();
    topDirty = true;
  } else if (t == "menu") {
    menuTitle = d["title"] | "";
    if (menuTitle == "Kairo") menuTitle = "";        // home shows the date instead
    menuBack = d["back"] | false;
    sliderKind = d["slider"] | "kairo";
    menuItems.clear();
    for (JsonVariant v : d["items"].as<JsonArray>()) menuItems.push_back(v.as<String>());
    for (int i = 0; i < 3; i++) keys[i] = d["keys"][i] | "";
    hasCard = d["card"].is<JsonObject>();
    cardK = d["card"]["k"] | ""; cardT = d["card"]["t"] | ""; cardS = d["card"]["s"] | "";
    menuSel = d["sel"] | 0;
    menuDirty = true;
  } else if (t == "next") {
    nextMin = d["min"] | -1;
    nextAt = millis();
    lastFace = 0;
  } else if (t == "timer") {
    uint32_t left = d["left"] | 0, total = d["total"] | 0;
    kTimerEnd = left ? millis() + left * 1000UL : 0;
    kTimerTotal = max(1UL, (unsigned long)total * 1000UL);
    lastFace = 0; topDirty = true;
  } else if (t == "toast") {
    toast = d["text"] | "";
    toastUntil = millis() + 3500;
    menuDirty = true;
    lightUp();
  } else if (t == "screen") {
    forcedOff = !(d["on"] | true);
  } else if (t == "bright") {
    leds.setBrightness(min((int)(d["leds"] | LED_MAX_BRIGHT), LED_MAX_BRIGHT));
  }
}

static String line;
static void pollSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      JsonDocument d;
      if (!deserializeJson(d, line)) handle(d);
      line = "";
    } else if (c != '\r' && line.length() < 4096) line += c;
  }
  if (linked && millis() - lastRx > 20000) { linked = false; lastFace = 0; topDirty = true; }  // the bridge sends the clock every 10 s
  if (kTimerEnd && millis() > kTimerEnd + 2000) { kTimerEnd = 0; lastFace = 0; topDirty = true; }
}

// ── setup / loop ──────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);
  for (uint8_t p : {PIN_BTN1, PIN_BTN2, PIN_BTN3, PIN_ENC_SW, PIN_ENC_A, PIN_ENC_B, PIN_FOCUS}) pinMode(p, INPUT_PULLUP);
  pinMode(PIN_RADAR_OUT, INPUT);
  analogReadResolution(12);
  attachInterrupt(PIN_ENC_A, encIsr, CHANGE);
  attachInterrupt(PIN_ENC_B, encIsr, CHANGE);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(PIN_RING, 5000, 8);
#else
  ledcSetup(5, 5000, 8);
  ledcAttachPin(PIN_RING, 5);
#endif

  // one reset pulse for both screens, then init both
  pinMode(PIN_RST, OUTPUT);
  digitalWrite(PIN_RST, LOW); delay(20);
  digitalWrite(PIN_RST, HIGH); delay(150);
  round_.init();
  menu_.init();
  menu_.setRotation(MENU_ROTATION);
  round_.fillScreen(C_BG);
  menu_.fillScreen(C_BG);
  face.setColorDepth(16);
  face.createSprite(240, 240);
  strip.setColorDepth(16);

  nvs.begin("desk", false);
  uint16_t cal[8];
  if (digitalRead(PIN_BTN3) == LOW) calibrateTouch();
  else if (nvs.getBytes("touch2", cal, sizeof(cal)) == sizeof(cal)) menu_.setTouchCalibrate(cal);

  leds.begin();
  leds.setBrightness(LED_MAX_BRIGHT);
  leds.clear();
  leds.show();

  Serial1.begin(256000, SERIAL_8N1, PIN_RADAR_RX, PIN_RADAR_TX);
  radar.begin(Serial1, false);
  hereLastSeen = millis();

  asleep = sleepBtn = digitalRead(PIN_FOCUS) == LOW;
  setScreens(!asleep);
  menuItems.clear();
  sendHello();
}

void loop() {
  pollSerial();
  pollButtons();
  pollEncoder();
  pollSleepButton();
  pollSlider();
  pollTouch();
  pollPresence();
  drawFace();
  drawMenu();
  drawLeds();
  drawRing();
  delay(2);
}
