# Panoul de pe birou (ESP32-S3)

Panoul are ecranul rotund (starea vocii), ecranul de 2,4" cu touch (meniul), 3 butoane, encoderul,
butonul de somn (cel metalic) cu inel LED, slider-ul, LED-urile RGBW și senzorul de prezență. E legat la Pi printr-un
singur cablu USB. Panoul doar desenează și raportează. Ce face fiecare buton hotărăște Kairo, în
`app/modules/desk.py`, deci o schimbi fără să reflashuiești.

## Piese

| Piesă | Model |
| --- | --- |
| Placa | ESP32-S3-DevKitC-1 N16 |
| Ecran rotund | 1,28" GC9A01, 240×240, SPI |
| Ecran meniu | 2,4" ILI9341, 240×320, SPI, touch XPT2046 |
| Butoane | 3 × Holy Panda (switch de tastatură) |
| Encoder | EC11, cu buton |
| Buton de somn | metalic 22 mm, cu reținere, inel LED alb 3–6 V |
| Slider | modul B10K |
| Prezență | HLK-LD2410C |
| LED-uri | SK6812 RGBW, 5 V |
| De cumpărat | 74AHCT125, un tranzistor NPN (BC547 / 2N2222) + rezistor 1 kΩ, condensator 1000 µF, rezistor 330 Ω, sursă 5 V pentru LED-uri |

## Cablare

Toți pinii sunt în `src/config.h`. Dacă legi altfel, schimbi doar acolo.

**Bus-ul SPI (comun pentru ambele ecrane și touch)**

| Semnal | ESP32-S3 | Ecran rotund | Ecran 2,4" | Touch (pe același modul 2,4") |
| --- | --- | --- | --- | --- |
| SCK | GPIO 12 | SCL | SCK | T_CLK |
| MOSI | GPIO 11 | SDA | SDI (MOSI) | T_DIN |
| MISO | GPIO 8 | – | **nelegat** (SDO) | T_DO |
| DC | GPIO 13 | DC | DC/RS | – |
| RESET | GPIO 14 | RES | RESET | – |
| CS | – | GPIO 10 | GPIO 9 | T_CS → GPIO 47 |
| Lumină | – | BLK → GPIO 15 | LED → GPIO 16 | T_IRQ nelegat |
| Alimentare | – | VCC 3V3 | VCC 5V (are regulator propriu) | – |

**Intrări** (fiecare între pin și GND, fără rezistoare)

| Ce | ESP32-S3 |
| --- | --- |
| Buton 1 (stânga, de obicei Vorbește) | GPIO 4 |
| Buton 2 (mijloc) | GPIO 5 |
| Buton 3 (dreapta) | GPIO 6 |
| Encoder A / B (C la GND) | GPIO 7 / GPIO 17 |
| Butonul encoderului | GPIO 18 |
| Butonul de somn: C la GND, NO la pin | GPIO 21 |
| Slider: VCC la **3V3**, GND, OTA la pin | GPIO 1 |

**Inelul LED al butonului de somn.** Cel mai simplu: LED+ la GPIO 41, LED− la GND (luminează puțin mai slab).
Pentru luminozitate maximă: LED+ la 5V, LED− la colectorul unui NPN, emitorul la GND, baza prin 1 kΩ la GPIO 41.

**LED-urile.** Până la ~10 LED-uri merg din pinul 5V al plăcii (luminozitatea e limitată în firmware). Peste atât, o sursă de 5 V separată merge direct la bandă. GND-ul sursei se leagă cu GND-ul ESP-ului.
Pune condensatorul de 1000 µF peste 5V/GND la intrarea benzii. Semnalul pleacă din GPIO 2, trece prin
74AHCT125 (alimentat la 5 V, pinul OE la GND) și apoi prin 330 Ω ajunge la DIN. Câte LED-uri ai și cât de
tare se aprind (maxim) setezi în `LED_COUNT` și `LED_MAX_BRIGHT`.

**Senzorul LD2410C.** VCC la 5V, GND, TX → GPIO 40, RX → GPIO 39, OUT → GPIO 42.

## Flashuire

1. Instalează [PlatformIO](https://platformio.org/install/cli) (sau extensia din VS Code).
2. Leagă placa pe portul USB-C marcat **USB** (cel nativ, nu „COM”).
3. Din folderul ăsta rulezi `pio run -t upload`. Dacă nu-l vede, ține apăsat **BOOT**, apasă **RST**, apoi dă drumul la BOOT.
4. Mută cablul în Pi. Pe Pi, `kairo-desk` găsește singur placa.

**Calibrarea touch-ului.** Ține butonul 3 apăsat când pornește placa, apoi atinge colțurile arătate.
Calibrarea rămâne salvată. Ecranul de meniu stă pe orizontală (`MENU_ROTATION 1` în `src/config.h`); dacă
imaginea iese cu capul în jos, pune 3. După ce schimbi rotația, calibrează touch-ul din nou.

**Cum arată.** Ecranul rotund nu scrie nimic: ora cu un inel care se umple până la următorul plan, o formă verde
când te ascultă, o cometă albă când se gândește, un glob alb care respiră când vorbește, inel portocaliu când
te cheamă. Ecranul de meniu e negru cu alb: jos sunt etichetele celor 3 butoane, care se schimbă după ecran.
Butonul metalic apăsat = somn: totul se stinge, Kairo tace; o apăsare pe orice buton aprinde ecranele 10 s.

**Fonturile** sunt Inter (licență SIL OFL), transformate în `src/fonts_vlw.h` de `tools/make_fonts.py`.

**Probă fără Pi.** `pio device monitor` arată ce trimite panoul. Lipește
`{"t":"menu","title":"Test","items":["Unu","Doi"],"sel":0,"keys":["A","B","C"]}` și apasă Enter.

## Protocolul (o linie JSON pe mesaj, 115200)

Panou → Pi: `hello` (fw, focus, here), `btn` (id 1–3, ev short/long), `enc` (d), `enc_btn` (ev),
`tap` (i, key 0–2 sau back), `focus` (on = somn), `slider` (v 0–1), `presence` (here, cm).

Pi → panou: `hi`, `clock` (hm, date), `menu` (title, items, sel, keys[3], card {k,t,s} sau null, back, slider),
`next` (time, title, min), `timer` (left, total în secunde), `sleep` (on), `toast` (text),
`voice` (state: idle, listening, thinking, speaking, sleep; level), `led` (mode: idle, listening, thinking, speaking, alert, sleep, off),
`ring` (on, off, breathe), `screen` (on), `bright` (leds).
