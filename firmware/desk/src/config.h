// Pins and sizes for the desk panel. Change here if you wire differently.
#pragma once

// shared SPI bus: both screens + the touch chip
#define PIN_SCK        12
#define PIN_MOSI       11
#define PIN_MISO        8   // only the touch chip (T_DO) talks back; leave the screen's SDO unconnected
#define PIN_DC         13   // DC/RS of both screens
#define PIN_RST        14   // RESET of both screens (pulsed once at boot)

#define PIN_CS_ROUND   10   // GC9A01 1.28" round, 240x240
#define PIN_BL_ROUND   15
#define PIN_CS_MENU     9   // ILI9341 2.4" mounted landscape (320x240)
#define PIN_BL_MENU    16
#define PIN_CS_TOUCH   47   // XPT2046 on the ILI9341 board (T_CS); T_CLK->SCK, T_DIN->MOSI, T_DO->MISO
#define MENU_ROTATION   1   // landscape. 3 = landscape turned 180° (try it if the picture is upside down)

// inputs, all to GND (internal pull-ups)
#define PIN_BTN1        4   // left soft key (mostly Vorbește)
#define PIN_BTN2        5   // middle soft key
#define PIN_BTN3        6   // right soft key (hold at boot = touch calibration)
#define PIN_ENC_A       7
#define PIN_ENC_B      17
#define PIN_ENC_SW     18
#define ENC_STEPS       4   // EC11: 4 transitions per click (set 2 if one click moves two rows)
#define PIN_FOCUS      21   // 22 mm latching button = Somn (sleep), NO contact (C to GND)
#define PIN_RING       41   // its white LED ring, through an NPN transistor (see README)
#define PIN_SLIDER      1   // B10K slide pot module, OTA pin; VCC to 3V3
#define SLIDER_INVERT   0

// LEDs: SK6812 RGBW through a 74AHCT125, powered from the separate 5 V supply (2 A fuse, common GND)
#define PIN_LEDS        2
#define LED_COUNT      20   // how many LEDs you have (about 20 on the desk)
#define LED_MAX_BRIGHT 90   // 0-255 cap, keeps the 5 V supply happy

// LD2410C presence sensor (256000 baud UART)
#define PIN_RADAR_RX   40   // ESP RX  <- sensor TX
#define PIN_RADAR_TX   39   // ESP TX  -> sensor RX
#define PIN_RADAR_OUT  42   // sensor OUT, used if the UART stays silent

#define SCREEN_OFF_S  120   // screens and LEDs go dark this long after you leave
#define PEEK_S         10   // asleep: a press lights the screens this long
#define LONG_PRESS_MS 600
