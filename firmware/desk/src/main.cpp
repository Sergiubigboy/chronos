// Kairo desk panel – ESP32-S3.
// Draws the round voice screen and the 2.4" menu screen, drives the RGBW LEDs and the focus button's ring,
// and reports buttons, encoder, focus button, slider, touch and presence to the Pi as JSON lines over USB.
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
#include "fonts_te.h"

static const char *FW = "desk-1.0";

// ── colours (Kairo's dark theme) ───────────────────────────────────
static const uint16_t C_BG = lgfx::color565(22, 20, 18);
static const uint16_t C_BG3 = lgfx::color565(46, 43, 40);
static const uint16_t C_LINE = lgfx::color565(60, 57, 52);
static const uint16_t C_TEXT = lgfx::color565(238, 236, 230);
static const uint16_t C_MUTED = lgfx::color565(166, 163, 156);
static const uint16_t C_FAINT = lgfx::color565(120, 117, 111);
static const uint16_t C_SIGNAL = lgfx::color565(64, 200, 112);
static const uint16_t C_WARM = lgfx::color565(240, 150, 60);
static const uint16_t C_BAD = lgfx::color565(230, 110, 90);

static const lgfx::U8g2font F_SMALL(u8g2_font_helvR10_te);
static const lgfx::U8g2font F_ROW(u8g2_font_helvR14_te);
static const lgfx::U8g2font F_ROW_B(u8g2_font_helvB14_te);
static const lgfx::U8g2font F_TITLE(u8g2_font_helvB18_te);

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
    p.panel_width = 240; p.panel_height = 320; p.invert = false; p.readable = false; p.bus_shared = true;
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
static LGFX_Sprite row(&menu_);
static Adafruit_NeoPixel leds(LED_COUNT, PIN_LEDS, NEO_GRBW + NEO_KHZ800);
static ld2410 radar;
static Preferences nvs;

// ── state from the Pi ─────────────────────────────────────────────
static String voiceState = "idle";
static float levelTarget = 0, level = 0;
static String ledMode = "idle", ledModeAfterAlert = "idle";
static uint32_t alertUntil = 0;
static String ringMode = "off";
static String clockHM = "--:--", clockDate = "";
static String menuTitle = "Kairo", menuHint = "";
static std::vector<String> menuItems;
static int menuSel = 0, menuFirst = 0;
static bool menuBack = false, menuDirty = true;
static String nextTime = "", nextTitle = "";
static String toast = "";
static uint32_t toastUntil = 0;
static bool forcedOff = false;
static bool linked = false;
static uint32_t lastRx = 0;

// ── state of the inputs ───────────────────────────────────────────
static bool here = true, hereRaw = true;
static uint32_t hereLastSeen = 0, awaySince = 0, lastPresenceTx = 0;
static uint16_t hereCm = 0;
static bool screensOn = true;
static bool focusOn = false;
static float slider = -1;

// ── output ────────────────────────────────────────────────────────
static void send(JsonDocument &d) {
  serializeJson(d, Serial);
  Serial.write('\n');
}

static void sendHello() {
  JsonDocument d;
  d["t"] = "hello"; d["fw"] = FW; d["focus"] = focusOn; d["here"] = here; d["leds"] = LED_COUNT;
  if (slider >= 0) d["slider"] = slider;
  send(d);
}

// ── buttons ───────────────────────────────────────────────────────
struct Button {
  uint8_t pin; const char *type; int id;
  bool down, longSent; uint32_t since, changed;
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
      if (pressed) { b.since = now; b.longSent = false; wake(); }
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
  wake();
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

// ── focus button, slider ──────────────────────────────────────────
static uint32_t focusChanged = 0;
static void pollFocus() {
  bool on = digitalRead(PIN_FOCUS) == LOW;
  if (on != focusOn && millis() - focusChanged > 60) {
    focusChanged = millis();
    focusOn = on;
    wake();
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
  if (slider < 0 || fabsf(r - slider) >= 0.02f) {
    bool first = slider < 0;
    slider = r;
    if (!first) {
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
  bool shouldBeOn = !forcedOff && (here || now - awaySince < SCREEN_OFF_S * 1000UL);
  if (shouldBeOn != screensOn) setScreens(shouldBeOn);
}

static void wake() {
  hereLastSeen = millis();
  if (!screensOn && !forcedOff) setScreens(true);
}

// ── LEDs ──────────────────────────────────────────────────────────
static uint32_t rgbw(uint8_t r, uint8_t g, uint8_t b, uint8_t w) { return leds.Color(r, g, b, w); }

static void drawLeds() {
  static uint32_t last = 0;
  uint32_t now = millis();
  if (now - last < 20) return;
  last = now;
  String mode = ledMode;
  if (alertUntil && now > alertUntil) { alertUntil = 0; ledMode = mode = ledModeAfterAlert; }
  if (!screensOn) mode = "off";
  float t = now / 1000.0f;
  for (int i = 0; i < LED_COUNT; i++) {
    uint32_t c = 0;
    if (mode == "idle") c = rgbw(0, 0, 0, 10);
    else if (mode == "focus") c = rgbw(0, 0, 0, 70);
    else if (mode == "listening") {
      float k = 0.25f + 0.75f * level;
      c = rgbw(0, 200 * k, 70 * k, 0);
    } else if (mode == "thinking") {
      float pos = fmodf(t * 10, LED_COUNT);
      float dist = fabsf(i - pos);
      dist = fminf(dist, LED_COUNT - dist);
      float k = fmaxf(0, 1 - dist / 3);
      c = rgbw(0, 30 + 170 * k, 10 + 60 * k, 0);
    } else if (mode == "speaking") {
      float k = 0.2f + 0.8f * level;
      c = rgbw(0, 180 * k, 60 * k, 20 * k);
    } else if (mode == "alert") {
      float k = 0.5f + 0.5f * sinf(t * 6.28f * 1.2f);
      c = rgbw(255 * k, 90 * k, 0, 0);
    }
    leds.setPixelColor(i, c);
  }
  leds.show();
}

// ── ring LED on the focus button ──────────────────────────────────
static void ringWrite(uint8_t duty) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(PIN_RING, duty);
#else
  ledcWrite(5, duty);
#endif
}
static void drawRing() {
  uint8_t duty = 0;
  if (!screensOn) duty = 0;
  else if (ringMode == "on") duty = 200;
  else if (ringMode == "breathe") duty = 40 + 160 * (0.5f + 0.5f * sinf(millis() / 600.0f));
  ringWrite(duty);
}

// ── screens ───────────────────────────────────────────────────────
static void setScreens(bool on) {
  screensOn = on;
  round_.setBrightness(on ? 180 : 0);
  menu_.setBrightness(on ? 200 : 0);
  if (on) menuDirty = true;
}

static String fit(LGFX_Sprite &s, const String &text, int maxW) {
  if (s.textWidth(text) <= maxW) return text;
  String t = text;
  while (t.length() > 1 && s.textWidth(t + "...") > maxW) {
    // drop one UTF-8 character
    int i = t.length() - 1;
    while (i > 0 && (t[i] & 0xC0) == 0x80) i--;
    t.remove(i);
  }
  return t + "...";
}

static uint32_t lastFace = 0;
static void drawFace() {
  uint32_t now = millis();
  bool animating = voiceState != "idle" && voiceState != "muted";
  if (alertUntil) animating = true;
  if (!screensOn) return;
  if (now - lastFace < (animating ? 33u : 500u)) return;
  lastFace = now;
  level += (levelTarget - level) * 0.35f;
  float t = now / 1000.0f;
  const int cx = 120, cy = 120;
  face.fillScreen(C_BG);
  if (voiceState == "listening") {
    int w = 6 + (int)(level * 22);
    face.fillArc(cx, cy, 118, 118 - w, 0, 360, C_SIGNAL);
    face.setFont(&F_ROW_B); face.setTextColor(C_TEXT); face.setTextDatum(middle_center);
    face.drawString("Te ascult", cx, cy);
  } else if (voiceState == "thinking") {
    face.drawCircle(cx, cy, 112, C_LINE);
    float a = fmodf(t * 300, 360);
    face.fillArc(cx, cy, 116, 106, a, a + 80, C_SIGNAL);
    face.setFont(&F_ROW_B); face.setTextColor(C_TEXT); face.setTextDatum(middle_center);
    face.drawString("Stai să mă uit", cx, cy);
  } else if (voiceState == "speaking") {
    for (int i = 0; i < 36; i++) {
      float ang = i * 10 * DEG_TO_RAD;
      float wob = 0.5f + 0.5f * sinf(t * 9 + i * 1.7f);
      int len = 6 + (int)(level * 34 * wob);
      int r0 = 80;
      face.drawWideLine(cx + cosf(ang) * r0, cy + sinf(ang) * r0, cx + cosf(ang) * (r0 + len), cy + sinf(ang) * (r0 + len),
                        3, C_SIGNAL);
    }
    face.setFont(&F_TITLE); face.setTextColor(C_TEXT); face.setTextDatum(middle_center);
    face.drawString("Kairo", cx, cy);
  } else {
    // idle or muted: the clock
    bool muted = voiceState == "muted";
    uint16_t ring = muted ? C_WARM : C_LINE;
    face.fillArc(cx, cy, 118, muted ? 112 : 116, 0, 360, ring);
    if (!muted) {
      float a = fmodf(t * 6, 360);  // a slow dot going round
      face.fillCircle(cx + cosf((a - 90) * DEG_TO_RAD) * 117, cy + sinf((a - 90) * DEG_TO_RAD) * 117, 3, C_SIGNAL);
    }
    face.setFont(&fonts::FreeSansBold24pt7b); face.setTextColor(C_TEXT); face.setTextDatum(middle_center);
    face.drawString(clockHM, cx, cy - 8);
    face.setFont(&F_SMALL); face.setTextColor(muted ? C_WARM : C_MUTED);
    face.drawString(muted ? "Focus" : clockDate, cx, cy + 34);
    if (!linked) { face.setTextColor(C_BAD); face.drawString("fără Pi", cx, cy + 56); }
  }
  if (alertUntil) {
    float k = 0.5f + 0.5f * sinf(t * 6.28f * 1.2f);
    face.fillArc(cx, cy, 119, 119 - (int)(4 + 8 * k), 0, 360, C_WARM);
  }
  face.pushSprite(0, 0);
}

static const int HEAD_H = 46, LIST_Y = 50, ROW_H = 44, VISIBLE = 5, FOOT_Y = 274;

static void drawMenu() {
  if (!screensOn) return;
  static uint32_t lastToastDraw = 0;
  bool toastActive = toastUntil && millis() < toastUntil;
  if (!toastActive && toastUntil) { toastUntil = 0; menuDirty = true; }
  if (!menuDirty) return;
  menuDirty = false;
  (void)lastToastDraw;

  // header
  row.createSprite(240, HEAD_H);
  row.fillScreen(C_BG);
  row.setTextDatum(middle_left);
  int x = 14;
  if (menuBack) { row.setFont(&F_TITLE); row.setTextColor(C_MUTED); row.drawString("<", 10, HEAD_H / 2); x = 30; }
  row.setFont(&F_TITLE); row.setTextColor(C_TEXT);
  row.drawString(fit(row, menuTitle, 160 - x), x, HEAD_H / 2);
  row.setFont(&F_SMALL); row.setTextColor(C_MUTED); row.setTextDatum(middle_right);
  row.drawString(clockHM, 228, HEAD_H / 2);
  row.drawFastHLine(0, HEAD_H - 1, 240, C_LINE);
  row.pushSprite(0, 0);
  row.deleteSprite();

  // list
  int n = menuItems.size();
  menuFirst = constrain(menuSel - 2, 0, max(0, n - VISIBLE));
  row.createSprite(240, ROW_H);
  for (int k = 0; k < VISIBLE; k++) {
    int i = menuFirst + k;
    row.fillScreen(C_BG);
    if (i < n) {
      bool sel = i == menuSel;
      if (sel) {
        row.fillRoundRect(6, 3, 228, ROW_H - 6, 6, C_BG3);
        row.fillRoundRect(6, 3, 4, ROW_H - 6, 2, C_SIGNAL);
      }
      row.setFont(sel ? &F_ROW_B : &F_ROW);
      row.setTextColor(sel ? C_TEXT : C_MUTED);
      row.setTextDatum(middle_left);
      row.drawString(fit(row, menuItems[i], 200), 20, ROW_H / 2);
    }
    row.pushSprite(0, LIST_Y + k * ROW_H);
  }
  row.deleteSprite();
  // scroll marks
  menu_.fillRect(236, LIST_Y, 4, VISIBLE * ROW_H, C_BG);
  if (n > VISIBLE) {
    int h = VISIBLE * ROW_H * VISIBLE / n;
    int y = LIST_Y + (VISIBLE * ROW_H - h) * menuFirst / max(1, n - VISIBLE);
    menu_.fillRoundRect(236, y, 3, h, 1, C_LINE);
  }

  // footer: the toast, or what comes next
  row.createSprite(240, 320 - FOOT_Y);
  row.fillScreen(toastActive ? C_BG3 : C_BG);
  row.drawFastHLine(0, 0, 240, C_LINE);
  row.setTextDatum(top_left);
  if (toastActive) {
    row.setFont(&F_SMALL); row.setTextColor(C_TEXT);
    // two lines at most
    String t = toast, l1 = t, l2 = "";
    if (row.textWidth(t) > 216) {
      int cut = t.length();
      while (cut > 0 && row.textWidth(t.substring(0, cut)) > 216) cut = t.lastIndexOf(' ', cut - 1);
      if (cut <= 0) cut = t.length() / 2;
      l1 = t.substring(0, cut); l2 = t.substring(cut + 1);
    }
    row.drawString(l1, 12, 10);
    row.drawString(fit(row, l2, 216), 12, 26);
  } else if (nextTitle.length()) {
    row.setFont(&F_SMALL); row.setTextColor(C_SIGNAL);
    row.drawString(nextTime.length() ? "URMEAZĂ · " + nextTime : "URMEAZĂ", 12, 8);
    row.setTextColor(C_TEXT);
    row.drawString(fit(row, nextTitle, 216), 12, 26);
  } else if (menuHint.length()) {
    row.setFont(&F_SMALL); row.setTextColor(C_FAINT);
    row.drawString(menuHint, 12, 18);
  }
  row.pushSprite(0, FOOT_Y);
  row.deleteSprite();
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
    wake();
    JsonDocument d;
    d["t"] = "tap";
    if (tp.y < HEAD_H) {
      if (!menuBack) { touching = now; return; }
      d["back"] = true;
    } else if (tp.y >= LIST_Y && tp.y < LIST_Y + VISIBLE * ROW_H) {
      int i = menuFirst + (tp.y - LIST_Y) / ROW_H;
      if (i >= (int)menuItems.size()) { touching = now; return; }
      menuSel = i; menuDirty = true;
      d["i"] = i;
    } else { touching = now; return; }
    send(d);
  }
  touching = now;
}

static void calibrateTouch() {
  menu_.fillScreen(C_BG);
  menu_.setFont(&F_ROW); menu_.setTextColor(C_TEXT); menu_.setTextDatum(middle_center);
  menu_.drawString("Atinge colțurile", 120, 150);
  uint16_t cal[8];
  menu_.calibrateTouch(cal, C_SIGNAL, C_BG, 14);
  nvs.putBytes("touch", cal, sizeof(cal));
  menu_.fillScreen(C_BG);
}

// ── messages from the Pi ──────────────────────────────────────────
static void handle(JsonDocument &d) {
  String t = d["t"] | "";
  linked = true;
  lastRx = millis();
  if (t == "hi") sendHello();
  else if (t == "voice") {
    String s = d["state"] | "idle";
    levelTarget = d["level"] | 0.0f;
    if (s != voiceState) { voiceState = s; lastFace = 0; }
  } else if (t == "led") {
    String m = d["mode"] | "idle";
    if (m == "alert") { if (!alertUntil) ledModeAfterAlert = ledMode; alertUntil = millis() + 5000; ledMode = "alert"; wake(); }
    else if (alertUntil) ledModeAfterAlert = m;
    else ledMode = m;
  } else if (t == "ring") ringMode = d["mode"] | "off";
  else if (t == "clock") {
    clockHM = d["hm"] | clockHM.c_str();
    clockDate = d["date"] | clockDate.c_str();
    lastFace = 0;
    menuDirty = true;
  } else if (t == "menu") {
    menuTitle = d["title"] | "";
    menuHint = d["hint"] | "";
    menuBack = d["back"] | false;
    menuItems.clear();
    for (JsonVariant v : d["items"].as<JsonArray>()) menuItems.push_back(v.as<String>());
    menuSel = d["sel"] | 0;
    menuDirty = true;
  } else if (t == "next") {
    nextTime = d["time"] | "";
    nextTitle = d["title"] | "";
    menuDirty = true;
  } else if (t == "toast") {
    toast = d["text"] | "";
    toastUntil = millis() + 3500;
    menuDirty = true;
    wake();
  } else if (t == "screen") {
    forcedOff = !(d["on"] | true);
    setScreens(!forcedOff);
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
  if (linked && millis() - lastRx > 20000) { linked = false; lastFace = 0; }  // the bridge sends the clock every 10 s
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
  row.setColorDepth(16);

  nvs.begin("desk", false);
  uint16_t cal[8];
  if (digitalRead(PIN_BTN3) == LOW || nvs.getBytes("touch", cal, sizeof(cal)) != sizeof(cal)) {
    if (digitalRead(PIN_BTN3) == LOW) calibrateTouch();
  } else {
    menu_.setTouchCalibrate(cal);
  }

  leds.begin();
  leds.setBrightness(LED_MAX_BRIGHT);
  leds.clear();
  leds.show();

  Serial1.begin(256000, SERIAL_8N1, PIN_RADAR_RX, PIN_RADAR_TX);
  radar.begin(Serial1, false);
  hereLastSeen = millis();

  focusOn = digitalRead(PIN_FOCUS) == LOW;
  setScreens(true);
  menuItems = {"Aștept Pi-ul..."};
  sendHello();
}

void loop() {
  pollSerial();
  pollButtons();
  pollEncoder();
  pollFocus();
  pollSlider();
  pollTouch();
  pollPresence();
  drawFace();
  drawMenu();
  drawLeds();
  drawRing();
  delay(2);
}
