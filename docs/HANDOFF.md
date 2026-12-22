# Kairo: predare

Pe scurt: Kairo e construit de la zero în repo-ul `chronos`, pe branch-ul `main`. Toate etapele din brief (0–8) au cod și teste (53 trec). Totul rulează local cu simulatoare. Pe Pi mai trebuie puse cheile și rulată migrarea pe datele tale reale, care încă nu mi-au ajuns.

## 1. Ce merge

**Bani.** Conturi, cheltuieli, încasări, transferuri, stoc (cumperi ca să revinzi), vânzări cu comisioane, datorii, proiecte (Pokémon, haine, print 3D, Moviris, cycling) cu profit pe proiect. Obiectivul de 30.000 € până la finalul lui 2027 se calculează pe averea netă: conturi + stoc la cost + bani de primit − datorii. Ai rapoarte pe săptămână și pe lună, plus „anulează” pentru ultima acțiune.

**Jurnal.** Intrări pe zi (ziua se termină la 05:00), poze, căutare, „acum un an”, rezumat săptămânal și export în Obsidian. Pe site are PIN separat, care se blochează singur după 15 minute.

**Creierul.** Un singur Claude (prin abonament, cu `claude setup-token`) folosit de Telegram, site și voce, cu aceleași unelte și aceeași memorie. Frazele simple („am dat 45 pe filament”, „am vândut boosterul cu 120”, „cântăresc 73”, „jurnal: …”, „anulează”) sunt înțelese instant și fără internet, înainte să ajungă la Claude.

**Planuri (tu vorbești, Kairo completează).** Nu mai ai formulare. Spui „mâine vreau să merg la sală” (cu sau fără oră) și apare un plan pe ziua aceea. Spui sau scrii în jurnal „am fost la sală” și planul se închide singur sau se notează ce ai făcut. Din ce faci de câteva ori pe săptămână, Kairo învață obiceiuri (de ex. sală luni/miercuri/vineri la 18:10) și te întreabă o dată dacă să le țină. Promisiunile spuse sunt stricte: Telegram → voce pe birou → LED-uri → insistă → ratat; fără oră, te întreabă de câteva ori pe zi. Obiceiurile învățate sunt blânde: o întrebare, apoi trec. Jetoane de amânare, ieșiri de urgență, mod „plecat”, dovezi, ton adaptiv, raport pentru arbitru: **toate se reglează din Setări** sau din chat.

**Rituri.** Briefing dimineața, planificare seara, raport săptămânal, raport de bani, backup noaptea (păstrează 14 copii).

**Acțiuni de casă.** Ce era „rutină” e acum un plan sau un obicei cu acțiuni atașate („mâine mă trezesc la 7” = plan de trezire cu lumini și muzică; „seara liniștită” = obicei cu acțiunile de seară).

**Casă.** LED-uri WLED, Home Assistant (aer condiționat, prezență la birou), muzică pe boxa Google. Muzica merge întâi prin Music Assistant, iar dacă nu merge, prin vechiul truc Google Assistant: „play … on Sergiu speaker”. Mai ai vremea (Open-Meteo) și autobuzele (GTFS de la transportlocal.ro), cu „când să plec ca să ajung la 18”.

**Site (PWA).** Merge pe telefon și pe desktop, are temă închisă și deschisă, adăugare rapidă cu butonul verde și se actualizează live. Îl poți instala pe ecranul telefonului din „Add to Home Screen”.

**Voce.** Cuvânt de trezire, apoi conversație live (Gemini Live) cu uneltele rapide plus `ask_brain` pentru restul. Dacă nu e cheie Gemini sau s-a atins limita zilei, merge pe varianta de rezervă: transcriere → Claude → TTS. Microfonul e oprit cât vorbește boxa. Limitele de cost pe zi se pot schimba din Setări.

**Hub de proiecte.** Îi scrii de oriunde „fă-mi un proiect nou: …”. Claude Code de pe Pi îl construiește într-un folder separat (`~/kairo-projects/<nume>`), fiecare rundă e un commit, iar rezumatul îți vine pe Telegram. Apoi zici ce să schimbe („proiect site: adaugă o pagină de contact”), întrebi cum merge sau anulezi ultima rundă. Proiectele n-au acces la datele lui Kairo sau la `.env`. Lista e pe site, la „Tot”. Se pornește cu `PROJECTS_ENABLED=true`.

**Modul dev.** Îi ceri o schimbare în cod. Kairo lucrează pe un branch separat, rulează testele și îți trimite diff-ul. Aplică doar după „Da”, apoi repornește și verifică. Dacă pică, revine singur la versiunea de dinainte. E oprit implicit.

## 2. Instalare pe Raspberry Pi, pas cu pas

Ai nevoie de un Pi 4 sau 5 cu Raspberry Pi OS Bookworm 64-bit, legat la rețea.

1. **Clonează repo-ul** (e public, deci datele tale nu intră niciodată în el):
   ```bash
   git clone -b main https://github.com/sergiubigboy/chronos.git ~/kairo
   cd ~/kairo
   ```
2. **Rulează instalarea.** Adaugă `--voice` dacă ai deja microfon și boxă la Pi:
   ```bash
   bash deploy/install_pi.sh            # sau: bash deploy/install_pi.sh --voice
   ```
   Scriptul instalează Python, Node, Claude Code și site-ul. Creează `.env` cu `SECRET_KEY`, `CORE_TOKEN` și două PIN-uri generate aleator (ți le afișează), apoi pornește serviciul `kairo-core`.
3. **Leagă creierul de abonamentul tău Claude:**
   ```bash
   claude setup-token        # te loghezi în browser, primești un token
   nano .env                 # CLAUDE_CODE_OAUTH_TOKEN=<tokenul>
   sudo systemctl restart kairo-core
   ```
4. **Telegram:**
   - În Telegram, la @BotFather: `/newbot` → pui tokenul în `TELEGRAM_BOT_TOKEN`.
   - La @userinfobot afli ID-ul tău numeric → îl pui în `TELEGRAM_OWNER_ID`. Oricine altcineva e ignorat.
   - Dacă refolosești botul vechi, **oprește întâi Chronos-ul vechi**: același token nu poate fi folosit de două programe deodată.
   - Pornești botul: `sudo systemctl enable --now kairo-telegram`, apoi îi scrii `/start`.
   - Poți lipi `.env`-ul vechi direct: Kairo înțelege și `TELEGRAM_CHAT_ID`, `WLED_IP_MAIN`/`WLED_IP_FLOOR` și URL-ul lung de la Home Assistant.
5. **Mută datele vechi.** Formatul a fost verificat pe mostra ta din 17 decembrie: conturile, tranzacțiile, stocul, vânzările, datoriile, jurnalul (105 înregistrări), greutatea, măsurătorile și configurația de autobuze trec, iar soldurile se potrivesc. Profilul, obiectivele, reminderele, mentenanța și proiectele de electronică intră în memoria lui Kairo. Automatizările vechi apar în raport, ca să le refaci vorbind. Copiezi `chronos_data.zip` pe Pi (de exemplu cu `scp`), **în afara repo-ului**:
   Oprește întâi `kairo-core` (la prima pornire își creează baza de date și migrarea s-ar ciocni cu el):
   ```bash
   sudo systemctl stop kairo-core
   .venv/bin/python -m migrations.chronos_data ~/chronos_data.zip
   # sau direct pe folderul vechi, fără zip (îl citește, nu-l modifică):
   .venv/bin/python -m migrations.chronos_data ~/paznic_project/chronos_data
   sudo systemctl start kairo-core
   ```
   Migrarea face întâi backup, nu modifică niciodată zip-ul și poate fi rulată de mai multe ori fără dubluri. La final scrie raportul în `data/migration_report.md`, cu totalurile pe fiecare cont înainte și după. **Compară totalurile cu aplicația veche.** Config-ul de autobuze (`transport/bus_config.json`) e copiat în `data/config/`.
6. **Site pe telefon de oriunde.** Instalează [Tailscale](https://tailscale.com) pe Pi și pe telefon. Deschizi `http://<nume-pi>:8420`, intri cu PIN-ul, apoi „Add to Home Screen”. Nu deschide portul 8420 în router.
7. **Casa (opțional, când ești gata):**
   - **WLED:** `WLED_URL=http://<ip-banda-led>`.
   - **Home Assistant:** `HA_URL`, plus `HA_TOKEN` din profilul tău HA (Long-lived access token). Verifică numele entităților: `HA_SPEAKER_ENTITY`, `HA_AC_ENTITY`, `HA_PRESENCE_ENTITY`.
   - **Muzică:** instalează add-on-ul Music Assistant în HA, cu Spotify ca sursă și boxa Google ca player. Ca rezervă, integrarea „Google Assistant SDK” din HA (vechiul truc). `MUSIC_BACKEND=auto` le încearcă pe rând.
   - **Autobuze:** fără nimic în plus, se descarcă GTFS-ul de la transportlocal.ro. Dacă link-ul se schimbă, pui calea sau URL-ul nou în `GTFS_PATH`. Formatul `data/config/bus_config.json` e descris mai jos.
8. **Vocea (opțional):**
   - `VOICE_ENABLED=true` și `GEMINI_API_KEY` de la aistudio.google.com.
   - Modelul implicit e `gemini-live-1`, modelul Live stabil de la Google, testat cu cheia ta pe 17 decembrie. Vocea vorbește cu tine, iar pentru lucrurile grele îl întreabă pe Claude în fundal și între timp îți spune că se uită.
   - Pentru TTS-ul de rezervă: `TTS_PROVIDER=azure` cu `TTS_API_KEY` (Azure Speech, vocea ro-RO-EmilNeural) sau `openai`.
   - Pornești cu `sudo systemctl enable --now kairo-voice`. Până antrenezi un model „Kairo”, cuvântul de trezire e „hey jarvis”.
   - Poți testa fără microfon: `.venv/bin/python -m app.voice --sim`.
9. **Hub de proiecte și modul dev:** după ce Claude Code e logat (pasul 3), pune `PROJECTS_ENABLED=true` în `.env` (modul dev se pornește din Setări, „Schimbări în cod”), apoi `sudo systemctl restart kairo-core`.
10. **Actualizări:** `bash deploy/update.sh`. Trage codul, rulează testele și repornește serviciile.

**Format `data/config/bus_config.json`.** E personal, deci nu intră în git:
```json
{"home": {"lat": 46.5, "lon": 24.5},
 "origins": [{"stop_id": "<id stație de lângă casă din GTFS>", "walk_min": 4}],
 "destinations": {"sala": {"label": "Sală", "aliases": ["gym", "sală"], "lat": 46.5, "lon": 24.5,
                           "stops": [{"stop_id": "<id stație lângă sală>"}]}}}
```

## 2b. Pe laptop (Windows), înainte de Pi

Ca să încerci vocea și site-ul pe laptop:

1. Ai nevoie de Python 3.10 sau mai nou (dacă îl ai deja, sari peste) și de [Git](https://git-scm.com/download/win). Python se ia de pe [python.org](https://www.python.org/downloads/), cu „Add python.exe to PATH” bifat.
2. Într-un terminal:
   ```
   git clone -b main https://github.com/sergiubigboy/chronos.git
   ```
3. Dublu-click pe `chronos\deploy\laptop.bat`. Prima dată îți cere cheia Gemini și, opțional, tokenul Claude. Apoi pornește Kairo și deschide singur pagina de voce (`http://localhost:8420/?voce=1`), unde intri cu PIN-ul 0000.
4. Apeși pe cercul verde și vorbești liber. Îl poți întrerupe oricând, iar pe ecran vezi ce a auzit și ce a răspuns. Merge și cu boxele laptopului, pentru că browserul anulează ecoul. La „detalii” vezi și schimbi modelul de voce.

Verificare: `.venv\Scripts\python -m app.diag` spune ce merge (LED-uri, Home Assistant, muzică, Gemini, Claude), iar `python scripts\e2e.py` face o conversație de test cap-coadă pe o copie goală a datelor.

Fără tokenul Claude, vocea răspunde singură la conversație liberă, dar nu are creierul principal pentru planuri sau analize. Site-ul complet apare doar dacă ai și Node.js instalat; altfel merge doar pagina de voce.

## 3. Chei și conturi necesare

| Ce | De unde | Obligatoriu? |
|---|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | `claude setup-token` (abonamentul Pro/Max) | da, pentru creier |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_ID` | @BotFather, @userinfobot | da, pentru Telegram |
| `HA_TOKEN` | Home Assistant → profil → Long-lived token | pentru casă |
| `GEMINI_API_KEY` | aistudio.google.com | pentru vocea live |
| `TTS_API_KEY` | Azure Speech (sau OpenAI) | pentru vocea de rezervă |
| `OPENAI_API_KEY` | platform.openai.com | opțional, transcrierea mesajelor vocale de pe Telegram (altfel merge cu Gemini) |
| Tailscale | tailscale.com | recomandat, pentru site de oriunde |

## 4. Ce nu e gata sau n-a fost încercat pe bune

- **Migrarea pe datele complete.** Am testat-o pe mostra ta reală (format identic) și pe date sintetice. Pe Pi o rulezi pe datele complete și verifici raportul.
- **Servicii reale.** Gemini (vocea live și transcrierea) a mers pe bune cu cheia ta. N-am putut apela din mediul meu Claude, Telegram, Azure TTS, Open-Meteo, Home Assistant și WLED (rețeaua ta de acasă nu se vede de aici). Codul urmează documentația lor și e acoperit de teste cu simulatoare, dar primul drum real poate scoate la iveală mici nepotriviri.
- **Partea audio pe Pi** (`SoundIO`: microfon, boxă, openWakeWord) n-a rulat pe hardware.
- **OpenAI Realtime** nu e implementat. Setarea există, dar azi trece pe varianta de rezervă.
- **Cuvântul de trezire „Kairo”** trebuie antrenat (openWakeWord are un notebook pentru asta).
- **Izolarea modului dev** se bazează pe: un worktree separat, fără `data/` și `.env`; reguli de interzicere în Claude Code; un mediu fără secrete; respingerea oricărui fișier din `data/` sau `.env` din commit. Pentru o izolare totală, vezi recomandarea 3.

## 5. Recomandări

1. Rulează întâi doar `kairo-core` și Telegram o săptămână, cu negocierea pe valorile implicite. Apoi umblă la butoanele din Setări. Întreabă-l pe Telegram „cum am stat cu planurile luna asta?”, ca să vezi câte ai făcut, amânat și ratat.
2. Fă backup-ul de noapte și pe un stick sau în cloud: `BACKUP_DIR=/media/usb/kairo` în `.env`.
3. Când pornești modul dev, rulează-l sub un utilizator Linux separat, care nu are drept de citire pe `data/` și `.env` (`chmod 700 data`, `chmod 600 .env` sunt deja puse de instalare).
4. Schimbă PIN-urile și păstrează `.env` doar pe Pi. Repo-ul e public: nu pune niciodată adresa sau date personale în cod.
5. Pentru o demonstrație fără date reale: `make demo`, cu PIN 0000.

## Terminalul de pe birou (Pi 5 + panou ESP32-S3)

- **Ecranul mare (HDMI):** pagina `/birou`, în Chromium kiosk. `bash deploy/install_pi.sh --desk` (sau doar `bash deploy/kiosk.sh`) pune `KIOSK_TOKEN` în `.env` și pornirea automată.
- **Panoul:** firmware în `firmware/desk/` (PlatformIO), cablarea și flashuirea în `firmware/desk/README.md`. Pe Pi, serviciul `kairo-desk` (`python -m app.desk`) îl leagă de Kairo. Fără panou: `python -m app.desk --sim`.
- **Ce face fiecare control:** `app/modules/desk.py`. Cele 3 butoane sunt taste contextuale: etichetele lor stau jos pe ecranul de meniu și se schimbă după ecran (Acasă/Azi: Vorbește · Făcut · Amână; Lumini: Vorbește · Stinge · Aprinde; Muzică: Înapoi · Pauză · Înainte; Sistem: Vorbește · Repornește · Oprește, cu a doua apăsare în 5 s). Lung pe 1 = oprește vorbitul, lung pe 2/3 = acasă. Encoderul = meniul (lung = înapoi). Butonul metalic = somn (ecrane și LED-uri stinse, Kairo tace, doar Telegram; Pi-ul rămâne pornit). Slider-ul = volumul lui Kairo, luminozitatea pe Lumini, volumul boxei pe Muzică. Repornirea/oprirea Pi-ului cer regula din `/etc/sudoers.d/kairo` (o pune `install_pi.sh`).
- **Prezența:** senzorul LD2410C de pe birou are prioritate față de Home Assistant cât timp raportează (5 min).
