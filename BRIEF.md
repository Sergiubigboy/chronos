# BRIEF – Asistentul personal

> Text extras din PDF-ul „Asistentul personal – brief complet și prompt de start” (16 dec 2026). Sursa de adevăr pentru construcție.

```text
Asistentul personal – brief complet și prompt
de start
 Dec 17, 2026 · Sergiu

Cum folosești documentul
Documentul e briefing-ul complet pentru agentul care construiește asistentul de la zero.
Exportă-l ca Markdown (BRIEF.md), pune-l în repo-ul nou sau atașează-l la proiect, apoi
lipește promptul de mai jos.

Ce pregătești înainte:

 1. Un repo nou pe GitHub (de exemplu kairo ), gol.
 2. Folderul chronos_data copiat de pe Raspberry Pi și arhivat ca chronos_data.zip . E
    în .gitignore , deci nu e pe GitHub: fără el nu se pot migra jurnalul și banii. Nu-l pune
    într-un repo public.
 3. O sesiune Claude Code (web sau desktop) pe repo-ul nou, cu acest document și
    arhiva atașate.

Promptul de start
 Citește COMPLET fișierul BRIEF.md înainte de orice. El conține tot contextul,
 deciziile și cercetarea. Unde promptul și BRIEF.md se contrazic, BRIEF.md
 câștigă.

 Rolul tău: ești arhitectul și inginerul principal al asistentului personal al
 lui Sergiu (nume de lucru: „Kairo”; numele final e într-o singură constantă
 de config, ușor de schimbat). E un „Jarvis” personal care rulează pe un
 Raspberry Pi pe biroul lui, cu voce, Telegram și o aplicație web (PWA) pentru
 telefon și laptop.

 Construiești TOTUL DE LA ZERO în acest repo. Proiectul vechi
 (https://github.com/Sergiubigboy/paznic_project) e doar referință pentru CE
 făcea, nu pentru CUM: nu copia cod, structură sau UI din el. Excepție: trucul
 de pornire a muzicii prin Home Assistant (vezi BRIEF.md, secțiunea despre
 muzică) poate fi reimplementat ca soluție de rezervă.

 Datele: Sergiu îți dă chronos_data.zip. Migrează integral și fără pierderi
jurnalul (logs/*.jsonl și journal_photos), banii (finance/*.json și
finance.json vechi) și greutatea (gym/weight_log.json, measurements.json).
Restul merge neatins în data/archive/ cu un README despre ce conține. Scrie
scripturi de migrare idempotente, cu raport (câte intrări, totaluri de bani
înainte/după) și teste care verifică că totalurile se potrivesc. Nu pune
datele personale în git: data/ e în .gitignore.

Mod de lucru:
- Lucrezi autonom, pe etape (BRIEF.md, secțiunea „Plan pe etape”), până
termini sau până la 17 decembrie 2026, ora 13:00 (București). Nu te opri să
pui întrebări: alege varianta cea mai rezonabilă, noteaz-o în
docs/DECISIONS.md și mergi mai departe.
- Înainte de cod, scrie docs/ARCHITECTURE.md și docs/PLAN.md. După fiecare
pas funcțional: teste, commit cu mesaj clar și actualizare în PROGRESS.md (ce
e gata, ce urmează, ce e blocat). Dacă sesiunea se oprește, următoarea
continuă din PROGRESS.md.
- Totul trebuie să ruleze și fără hardware: simulatoare/mock-uri pentru LED-
uri (WLED), Home Assistant, microfon și difuzor, ca să poți testa în cloud.
Hardware-ul real se activează din .env.
- Secretele doar în .env (cu .env.example documentat). Niciun token în cod
sau în commit-uri.
- Folosește skill-urile pe care le ai pentru design web, UI și review, și
caută pe internet când ai nevoie de documentație actuală (API-uri, versiuni,
prețuri).
- UI-ul trebuie să arate făcut de mână, nu generic: urmează direcția din
BRIEF.md (secțiunea „Design și UI”), fă capturi de ecran și critică-le
înainte să consideri o pagină gata.
- Comunici cu Sergiu în română. Codul, numele și comentariile sunt în
engleză; textele din aplicație sunt în română.

Prioritatea, în ordine: (1) bani și jurnal, funcționale și migrate; (2)
creierul AI unic + Telegram; (3) angajamente/reminder-e care chiar te
contactează și negociază; (4) rutine (ex: trezirea cu LED-uri + muzică)
create prin conversație; (5) muzică, LED-uri, autobuze, vreme; (6) vocea live
pe Pi; (7) modul „dev”, în care asistentul își modifică propriul cod la
cerere, în siguranță.

La final scrie docs/HANDOFF.md în română: ce merge, cum îl instalez pe Pi pas
cu pas, ce chei și conturi îmi trebuie, ce n-ai apucat și ce recomanzi să
facă următoarea sesiune.
Cine e Sergiu și cum lucrează
Asistentul e construit pentru un singur om. Contextul de mai jos decide ce contează și ce
nu.

    Vorbește în română (adesea dictat vocal, deci cu greșeli de transcriere: „movie list”
    înseamnă Moviris, firma lui). Locuiește în Târgu Mureș.
    Are iPhone, laptop și un Raspberry Pi pe birou, într-o carcasă printată 3D numită
    Chronos, în stil „Japanese tech”. Carcasa are bandă LED (WLED), radar de prezență
    LD2410C și un PS3 Eye folosit ca microfon.
    Ține cursuri de indoor cycling și face reselling (Pokémon, haine). Printează 3D pe
    Bambu Lab. E asociat în Moviris (ochelari) și are o cerere de brevet la OSIM. Obiectiv:
    ~30.000 € până în 2027 din afaceri proprii, deci urmărirea banilor (cheltuit, primit, stoc,
    vânzări) e centrală.
    Merge la sală de ~2 ani și vrea să ia în masă (țintă ~3.200 kcal/zi). Problema reală e
    constanța: amână mesele, uită să mănânce când lucrează, a pierdut ritmul la sală în
    ultimele luni.
    A încercat Opal, Screen Time și multe aplicații. Le-a abandonat de fiecare dată după o
    ruptură de ritm, pentru că erau rigide.
    Lucrează cu un vault Obsidian (Work/Vault) și cu Claude Code în el, ca „second brain”
    pentru toate proiectele.
    Vrea să înțeleagă sistemul și să-l poată schimba vorbind cu el, nu să editeze cod de
    mână.
    Folosește acum mai ales banii și jurnalul. Restul trebuie să-și câștige locul fiind util, nu
    doar prezent.

Viziunea: un singur asistent, peste tot
Un singur asistent cu o singură memorie, care controlează tot sistemul și îl poate schimba
la cerere. Fie că îi vorbești pe birou, îi scrii pe Telegram sau te uiți în aplicația web, e același
„cineva”.

Principii:

  1. Un singur creier, mai multe guri. Vocea, Telegramul și web-ul sunt doar interfețe.
     Toate ajung la același agent, cu aceleași unelte, aceeași memorie și aceeași listă de
     angajamente. Nu mai există „agent de muzică”, „agent de jurnal” ș.a.m.d. cu memorii
     separate.
 2. Proactiv, nu pasiv. Asistentul te contactează el: planificarea de seară, check-in-uri,
    negociere, rapoarte. Un reminder pe care îl ignori nu e un reminder.
 3. Totul se poate face vorbind. O rutină nouă („când mă trezesc, aprinde LED-urile încet
    în 10 minute, apoi pune muzică”) se creează dintr-o propoziție, nu dintr-o pagină de
    setări. Web-ul arată și permite ajustări fine.
 4. Controlează fiecare colț al aplicației. Orice poate face UI-ul, poate face și agentul,
    printr-o unealtă. În modul dev, poate schimba și codul.
 5. Datele sunt ale lui Sergiu. Stocare locală pe Pi, în formate deschise, cu backup.
    Jurnalul și banii nu se pierd niciodată.
 6. Ieftin de rulat. Creierul folosește abonamentul Claude existent. Vocea live și TTS-ul
    sunt singurele costuri variabile, cu limite configurabile.

Numele: custom, în spiritul lui Jarvis, dar nu „Jarvis”. Variante: Kairo (de la „kairos”,
momentul potrivit, se potrivește cu productivitatea), Orin, Vega, Nox. Criterii pentru wake
word: 2–3 silabe, sunete distincte, să nu semene cu cuvinte uzuale în română. Numele stă
într-o singură setare.

Ce păstrăm din proiectul vechi și migrarea datelor
Proiectul vechi (paznic_project, Python + Flask, ~21.000 de linii) are idei bune și execuție
obosită. Se păstrează ideile, nu codul. Sergiu nu suportă partea de business și UI-ul îl
consideră „AI slop”.

 Ce făcea                     Cum făcea                          Decizie

 Muzică pe boxa Google        Home Assistant + Google            Păstrăm ca rezervă; încercăm
                              Assistant SDK: trimitea textul     întâi Music Assistant (vezi
                              „play … on Sergiu speaker”;        Research)
                              pauză/reluare la wake word

 Bani                         Conturi, tranzacții, datorii,      Refacem complet, cu alt
                              stoc activ/vândut, vânzări,        model de date și alt UI; e
                              investiții, în JSON-uri separate   modulul principal

 Jurnal                       Intrări JSONL zilnice, poze,       Refacem; foarte important;
                              dictare, blocare cu parolă         păstrăm blocarea

 Greutate și măsurători       JSON-uri în gym/                   Modul mic în „Sănătate”
 Ce făcea                     Cum făcea                           Decizie

 Autobuze Târgu Mureș         GTFS static de la                   Păstrăm logica (îi plăcea
                              transportlocal.ro, preprocesat;     mult); reimplementăm curat
                              sortare după ora de sosire,
                              comparație cu mersul pe jos

 LED-uri                      WLED prin HTTP, scene, zone         Păstrăm; scenele devin
                                                                  acțiuni folosite în rutine

 Automatizări                 Motor propriu cu declanșatori       Refacem ca „rutine” create
                              (oră, răsărit) și acțiuni           prin conversație

 Reminder-e, task-uri         Patru liste separate care în        Înlocuim cu un singur model:
 zilnice, ținte, mentenanță   practică nu-i aminteau nimic        Angajamente (vezi Module)

 Voce                         openWakeWord + Gemini Live          Refacem cu stack-ul din
                              + edge-tts; text prin claude -      Research
                              p

 Home Assistant               Aer condiționat, vreme locală,      Păstrăm ca unelte
                              prezență

 Export Obsidian              Export în vault                     Devine memoria de lungă
                                                                  durată în Markdown

 Electronics, „finance        Pagini și efecte                    Nu le refacem; doar arhivă
 ship” 3D, emoții, terminal

Migrarea datelor din chronos_data
Folderul e pe Pi și nu e în git. Sergiu îl trimite ca chronos_data.zip .

 Sursă veche                                Ce conține          Unde ajunge

  logs/*.jsonl + journal_photos/            Jurnalul            Tabela de jurnal + fișiere
                                                                Markdown zilnice în vault;
                                                                pozele păstrate

  finance/accounts.json ,                   Banii               Modelul nou de bani, fără
  transactions.json , debts.json ,                              pierderi; totalurile verificate cu
  inventory_active.json ,                                       un test
  inventory_sold.json , sales.json ,
  investment_log.json
 Sursă veche                                Ce conține         Unde ajunge

  finance.json (vechi)                      Format vechi       Comparat cu cel nou; ce
                                            de bani            lipsește se importă

  gym/weight_log.json ,                     Greutate,          Modulul Sănătate
  measurements.json , profile.json          măsurători

  transport/bus_config.json                 Stații și          Configurația modulului de
                                            destinații         autobuze

  scenes.json , automatizările              Scene LED,         Importate ca punct de plecare,
                                            rutine             dacă se pot înțelege

 Restul (targets, reminders, daily_tasks,   Date               data/archive/ , neatinse, cu
 maintenance, electronics, theme, logs      secundare          README
 de sistem, chromadb)

Reguli: migrarea e idempotentă (o poți rula de mai multe ori), face backup înainte, scoate
un raport (câte intrări, sume pe cont înainte și după) și nu scrie nimic peste datele sursă.

Module și cerințe
Zece module, toate expuse ca unelte pentru agent și ca pagini/secțiuni în web. Ordinea e
prioritatea.

1. Bani (cel mai folosit)
    Conturi (cash, card, Revolut etc.), tranzacții intrare/ieșire, transferuri între conturi,
    RON și EUR cu curs salvat la data tranzacției.
    Fiecare tranzacție poate avea un „proiect”: Pokémon, haine, print 3D, Moviris, cycling,
    personal. Raport de profit pe proiect, nu doar pe categorie.
    Stoc și vânzări pentru reselling: cumpărat la X, vândut la Y, comisioane, profit pe
    bucată, cât stă un produs nevândut.
    Datorii (cine îmi datorează, cui datorez).
    Progres spre ținta de ~30.000 € până în 2027.
    Adăugare rapidă în limbaj natural, pe voce sau Telegram: „am dat 45 de lei pe filament”,
    „am vândut boosterul cu 120 pe Vinted”. Agentul confirmă într-o linie și permite
    „anulează”.
    Raport săptămânal și lunar trimis automat pe Telegram.
2. Jurnal (foarte important)
    Intrări prin voce, Telegram sau web; poze atașate; o zi poate avea mai multe intrări.
    Seara, agentul întreabă cum a fost ziua, împreună cu planificarea pentru mâine.
    Căutare, „acum un an în ziua asta”, rezumat săptămânal scris de AI.
    Blocare cu PIN în web. Fiecare zi exportată și ca Markdown în vault-ul Obsidian.

3. Angajamente (înlocuiește reminder-e, task-uri, ținte, mentenanță)
Un singur model pentru tot ce trebuie făcut. Asta rezolvă haosul vechi, în care patru liste
făceau același lucru și niciuna nu-i amintea nimic.

    Câmpuri: ce, când (oră fixă, fereastră, termen, recurență), importantă, dovadă cerută
    (nimic, răspuns, poză, mai târziu atingere NFC), stare.
    Mașină de stări în cod: planificat → activ → amânat (cu nouă oră) → făcut / ratat /
    anulat. Regulile stau în cod, nu în LLM, ca agentul să nu poată fi „convins” să renunțe.
    Negociere: amânări limitate pe zi (de exemplu 2 jetoane), fiecare cu oră nouă concretă.
    Mod vacanță sau „plecat o săptămână”, care nu contează ca eșec.
    Escaladare în trepte, configurabilă: mesaj pe Telegram → mesaj vocal pe birou → LED-
    uri pulsate → repetare insistentă → consemnat ca ratat și discutat seara.
    Ritualuri: planificarea de seară („ce faci mâine?”), briefing-ul de dimineață, raportul
    săptămânal cu tipare („marțea la 15:00 amâni mereu”).
    Ton adaptiv: blând la început și după o perioadă grea, mai ferm când merge bine.

4. Rutine (fluxuri create prin conversație)
    Declanșatori: oră, răsărit/apus, alarmă de trezire, prezență la birou (radar), un
    angajament îndeplinit sau ratat, un mesaj.
    Pași: LED-uri (inclusiv creștere lentă pe X minute), muzică (playlist, volum care
    crește), vorbire (briefing), așteptare, condiții simple.
    Exemplul de referință: trezirea. LED-urile se aprind treptat, apoi pornește muzica, apoi
    briefing-ul zilei. Se creează dintr-o propoziție: „mâine mă trezesc la 7, fă-mi trezirea
    obișnuită”.
    Web: o linie de timp care arată ce se întâmplă și când, cu ajustări prin tragere. Nu o
    pagină dedicată doar trezirii.
5. Mese și calorii
    Poză pe Telegram → estimare orientativă (interval, nu grame) → progres spre ~3.200
    kcal/zi.
    Legat de angajamente: dacă până la ora X n-a mai mâncat, agentul insistă.

6. Sănătate (mic)
Greutate, măsurători, sesiuni de sală, grafic simplu. Fără sfaturi medicale.

7. Casă
LED-uri WLED (scene, zone, culori), muzică pe boxa Google, aer condiționat, vreme și
prezență prin Home Assistant.

8. Transport
Autobuzele din Târgu Mureș (GTFS de la transportlocal.ro), „când plec ca să ajung la sală la
18:00”, comparație cu mersul pe jos. Poate declanșa un angajament („pleacă în 5 minute”).

9. Memorie
Profil (preferințe stabile), fapte, rezumate de conversații și tipare, în Markdown în vault
( Assistant/ ), plus baza de date pentru tot ce e structurat. Agentul citește selectiv, nu
tot.

10. Modul dev: asistentul își schimbă codul
    Sergiu cere o schimbare („pune graficul de bani în dreapta”, „adaugă o categorie”).
    Agentul lucrează pe un branch, rulează testele, arată diff-ul și o captură, așteaptă „da”,
    apoi face merge și repornește serviciul.
    Dacă după repornire ceva cade (health check), revine automat la versiunea anterioară.
    Datele și secretele nu sunt niciodată atinse de modul dev.

Research 2026: cum se face un „Jarvis” bun
Pe scurt: creierul pe abonamentul Claude prin Agent SDK, vocea live printr-un model
realtime separat care deleagă gândirea grea la Claude, wake word local cu
openWakeWord și muzica prin Music Assistant. Situația e cea de la 17 decembrie 2026;
agentul care construiește verifică din nou prețurile și versiunile.
Creierul: Claude pe contul tău, nu prin API
   Calea oficială e Claude Agent SDK (Python sau TypeScript), autentificat cu tokenul de
   abonament dat de claude setup-token (variabila CLAUDE_CODE_OAUTH_TOKEN ).
   Proiectul vechi făcea asta deja cu claude -p .
   Starea actuală: ultima actualizare a paginii de suport Anthropic e din 7 octombrie
   2026. Logat cu planul, Agent SDK și claude -p consumă din limitele abonamentului.
   Schimbarea anunțată pentru 15 iunie 2026 (credit separat) a fost suspendată.
   Regula: login-ul cu abonament e pentru uz individual obișnuit. Dacă asistentul devine
   vreodată produs pentru alții, trebuie trecut pe cheie API.
   Recomandare tehnică: un singur proces de agent care rămâne pornit (sesiune
   persistentă), nu un claude -p nou la fiecare mesaj, ca să eviți secundele de pornire.
   Uneltele asistentului se expun ca server MCP intern.

Vocea live
   Claude nu are, din ce am găsit, un API public de voce în timp real (speech-to-speech).
   Modul vocal există doar în aplicațiile Claude. Deci conversația vocală fluidă, cu
   întreruperi, cere alt model realtime.
   Opțiuni realtime în 2026: Gemini Live (Google), GPT-Realtime-2 (OpenAI), Inworld
   Realtime (care poate folosi și Claude ca model, dar plătit prin API, nu prin abonament).
   Atenție: Google a oprit modelele Gemini 3.1 Flash Live Preview și Gemini 2.5 Flash
   Native Audio pe 17 noiembrie 2026. Codul vechi folosea Gemini Live, deci probabil nu
   mai merge cum era.
   Preț orientativ Gemini 3.8 Live: ~0,005 $/minut audio ascultat și ~0,018 $/minut audio
   vorbit. La 30 de minute de conversație pe zi, cam 10 $/lună (estimare). Necesită limită
   zilnică de cost în config.
   Arhitectura recomandată: „fațadă vocală + creier Claude”. Modelul realtime ascultă și
   vorbește; are unelte rapide (LED, muzică, timer, „cât am cheltuit azi”) și o unealtă
    ask_brain care trimite orice cere memorie, judecată sau scriere de date la agentul
   Claude. Agentul Claude are aceeași memorie ca în Telegram. Modelul realtime e
   interschimbabil prin config.
   Rezervă fără model realtime: wake word → transcriere → Claude → TTS. Mai lent (2–4
   secunde), dar folosește doar abonamentul plus TTS.
Wake word cu nume custom
   openWakeWord: gratuit, open-source, rulează pe Pi; modelul custom se antrenează cu
   un notebook Colab. Proiectul vechi îl folosea deja pe onnxruntime.
   Porcupine (Picovoice): mai precis și foarte ușor (0,6% CPU pe Pi 5), dar comunitatea
   Home Assistant discută închiderea planului gratuit. Doar dacă openWakeWord dă
   prea multe alarme false.
   Recomandare: openWakeWord cu un model antrenat pe numele ales + verificare
   scurtă după activare, ca să nu pornească aiurea.

Text-to-speech (doar pentru varianta de rezervă și anunțuri)

 Opțiune              Română        Cost                           Notă

 ElevenLabs           Da (70+       Abonament                      Cea mai bună calitate
                      limbi)                                       comercială

 Cartesia Sonic 3.6   Da (44 de     Pay-as-you-go                  Latență foarte mică
                      limbi)

 Azure Neural         Da            ~15 $ / 1 mil. caractere, cu   Ieftin și stabil
                                    nivel gratuit

 edge-tts (folosit    Da            Gratuit, neoficial             Poate să se strice
 înainte)                                                          oricând

 Kokoro, Piper        Slab sau      Gratuit                        Buni în engleză, nu
 (local)              deloc                                        pentru română

Nu folosi OpenAI tts-1 sau gpt-4o-mini-tts: sunt programate pentru retragere pe 6
ianuarie 2027.

Muzica pe boxa Google
   Problema veche: Spotify API poate porni muzica doar pe un dispozitiv deja activ. Trucul
   lui Sergiu: Home Assistant trimite comanda text „play … on Sergiu speaker” prin
   Google Assistant SDK, iar boxa pornește Spotify singură.
   Soluția mai bună de încercat întâi: Music Assistant (add-on Home Assistant, versiunea
   2.7 din decembrie 2025), compatibil Google Cast și cu Spotify ca sursă. Reda direct pe
   boxa Cast, fără dispozitiv activ în prealabil, și expune cozi, playlist-uri și volum.
    Motiv în plus: în mai 2026, Spotify a confirmat că dispozitivele Google Cast dispar din
    Spotify Connect, iar soluția lor oficială era pornirea prin Google Assistant sau Google
    Home.
    Implementare: un singur serviciu music cu două backend-uri: Music Assistant
    (implicit) și Google Assistant SDK prin Home Assistant (rezervă, trucul vechi). Rezerva
    se încearcă automat dacă primul eșuează.

Telegram
    Pentru asistentul permanent: un bot propriu (de exemplu aiogram sau python-
    telegram-bot) conectat la același agent, cu acces doar pentru ID-ul lui Sergiu. Suportă
    text, voce (transcrisă), poze (mese, bonuri) și butoane („fac acum”, „peste 30 min”, „nu
    azi”).
    Pentru modul dev: Claude Code Channels (lansat în martie 2026, research preview)
    leagă o sesiune Claude Code de Telegram. Bun pentru „schimbă X în cod” de pe
    telefon. Nu înlocuiește botul permanent.

Hardware audio
    Pe Pi 5 merge totul ce e local (wake word, logică, web). Modelele mari rulate local pe Pi
    răspund în 8–25 de secunde, deci nu sunt o opțiune pentru conversație.
    Proiectul vechi avea probleme de ecou (asistentul se auzea singur în difuzor). Un
    microfon cu anulare de ecou hardware (de exemplu ReSpeaker cu XVF3800) e mai
    sigur decât PS3 Eye. Până atunci, codul blochează microfonul cât timp boxa redă.

Arhitectura propusă
Un nucleu în Python pe Pi, care conține agentul, datele și programatorul de evenimente.
Vocea, Telegramul și web-ul sunt clienți ai acestui nucleu. Agentul care construiește poate
schimba alegerile, cu motivul notat în DECISIONS.md.

Fluxul: voce (Pi) / Telegram / web (PWA) → nucleu (API + evenimente) → agentul Claude
(Agent SDK, sesiune persistentă) → unelte (bani, jurnal, angajamente, rutine, casă,
transport, memorie) → bază de date + vault Obsidian. Programatorul declanșează
angajamente și rutine și trimite mesaje proactive prin aceeași cale.
Componentă        Recomandare                            De ce

Backend           Python 3.12+, FastAPI, asyncio         Bibliotecile audio și de wake word
                                                         sunt în Python; Agent SDK are
                                                         versiune Python

Date              SQLite (mod WAL), migrări              Simplu, robust pe Pi, ușor de făcut
                  versionate; sumele în bani             backup
                  (întregi), nu float

Memorie           Markdown în vault-ul Obsidian          Sergiu îi poate citi și edita
                  ( Assistant/ ) + tabele pentru         memoria
                  fapte

Programator       APScheduler sau un planificator        Angajamentele și rutinele
                  propriu, cu persistență                supraviețuiesc repornirilor

Agent             Claude Agent SDK cu unelte             O singură listă de unelte pentru
                  proprii expuse ca server MCP           voce, Telegram și web
                  intern

Voce              Proces separat: openWakeWord →         Dacă vocea cade, restul merge
                  model realtime (Gemini Live
                  implicit) cu unealta ask_brain

Telegram          Proces separat, bot propriu, un        Mereu pornit, independent de
                  singur utilizator permis               vocea de pe birou

Web               PWA cu React + Vite + TypeScript,      Instalabilă pe iPhone, rapidă, cu
                  servită de FastAPI; actualizări live   componente bune
                  prin WebSocket

Integrări         WLED (HTTP JSON), Home                 Toate locale și ieftine
                  Assistant (REST + WebSocket),
                  Music Assistant (prin HA), GTFS
                  Târgu Mureș

Acces din afara   Tailscale                              Fără porturi deschise spre
casei                                                    internet

Pornire           Servicii systemd, script de            Repornește singur; baza pentru
                  instalare pentru Pi, health check      rollback-ul din modul dev
 Componentă          Recomandare                          De ce

 Backup              Copie zilnică a bazei de date și a   Jurnalul și banii nu au voie să se
                     pozelor (de exemplu pe disc          piardă
                     extern sau în cloud)

Structura repo-ului (orientativ):

 app/core/          API, evenimente, configurare, securitate
 app/agent/         agentul Claude, prompturi, unelte (MCP)
 app/modules/       finance, journal, commitments, routines, meals, health,
 home, transit, memory
 app/integrations/ wled, home_assistant, music, gtfs, telegram, voice
 app/scheduler/     programator și ritualuri (seară, dimineață, săptămânal)
 web/               PWA (React + Vite)
 migrations/        schema DB + migrarea din chronos_data
 deploy/            systemd, instalare Pi, backup
 tests/             unitare + integrare cu simulatoare
 docs/              ARCHITECTURE, PLAN, DECISIONS, PROGRESS, HANDOFF
 data/              (în .gitignore) DB, poze, arhivă

Securitate: web cu login (PIN + dispozitive de încredere), Telegram doar pentru ID-ul lui
Sergiu, jurnalul blocat separat, nicio cheie în cod, iar modul dev nu are acces la data/ și
.env .

Productivitate și accountability
Asistentul e și prototipul ideii de produs „secretarul vieții”, discutată pe 16 decembrie
2026. Tot ce se construiește la Angajamente trebuie să poată deveni mai târziu produs.
Detalii complete: research-ul ideii și modelul de business.

Ideea: un agent care seara te întreabă ce faci mâine, iar a doua zi negociază cu tine ca un
prieten care te cunoaște, nu ca o alarmă. E legat de un obiect fizic de pe birou, care costă
mai mult efort să-l oprești decât să faci acțiunea.

Ce s-a stabilit:

    Aplicațiile rigide (Opal, Screen Time) au eșuat pentru că nu știu de „peste 10 minute”
    sau „sunt plecat o săptămână”. Negocierea flexibilă, dar cu limite, e diferența.
    Regulile (număr de amânări, consecințe) stau în cod, ca agentul să nu poată fi
    îmblânzit.
    Început blând, ca să se formeze relația; ton mai ferm când merge bine.
    Un arbitru uman opțional (un prieten care primește raportul) crește mult rata de
    reușită.
    Mod vacanță și un „fail switch” de urgență limitat și vizibil în raport.
    Pe termen lung: confirmare prin mișcare fizică. Un token NFC stă la frigider; alarma de
    pe birou se oprește când îl aduci și îl atingi de hub. Până atunci, telefonul plus stickere
    NFC și automatizări iOS Shortcuts pot trimite confirmarea la nucleu printr-un
    endpoint.

Ce înseamnă pentru cod acum: modelul Angajamente, ritualul de seară, escaladarea în
trepte, un endpoint /confirm/{token} pentru dovezi fizice (NFC, Shortcuts) și
măsurători de folosire (câte angajamente făcute, amânate, ratate; de câte ori a fost oprit
asistentul), ca ideea de produs să poată fi testată pe Sergiu.

Design și UI
UI-ul vechi e considerat „AI slop”. Cel nou trebuie să arate ca un instrument făcut cu grijă
pentru un singur om, în același limbaj vizual ca dispozitivul Chronos: „Japanese tech”,
industrial, calm, precis.

Direcție:

    Referințe de calitate (nu de copiat): obiectele și interfețele Teenage Engineering,
    Braun/Dieter Rams, aplicații ca Things și Linear. Tipografia face ierarhia, nu cardurile
    colorate.
    Implicit întunecat (biroul noaptea), cu variantă deschisă. Un singur accent de culoare,
    folosit cu sens (de exemplu doar pentru „acum” și pentru acțiuni).
    Cifre tabulare și monospace pentru bani și ore. Sumele sunt eroul paginii Bani.
    Densitate bună: multă informație, fără aglomerare. Spațiere și grid consecvente.
    Mișcare discretă și rapidă, doar unde explică ceva. Nimic care încetinește adăugarea
    unei cheltuieli.
    De evitat: gradiente mov, glassmorphism peste tot, emoji în loc de iconițe, grile
    generice de carduri, umbre mari, texte de marketing în aplicație, efecte 3D decorative
    (ca „finance ship”).

Ecrane principale:
 Ecran           Ce arată

 Azi             Ora, următorul angajament, banii azi/lună, mesele
                 vs ținta, următorul autobuz, ultimul mesaj al
                 asistentului

 Bani            Solduri, tranzacții, proiecte cu profit, stoc și
                 vânzări, progres spre 30.000 €; adăugare în 2
                 secunde

 Jurnal          Zile, scriere și dictare, poze, căutare, „acum un an”;
                 blocat cu PIN

 Angajamente     Azi, săptămâna, istoric cu tipare, raport

 Rutine          Linie de timp a zilei cu rutinele și pașii lor

 Casă            LED-uri, muzică, AC, vreme

 Chat            Aceeași conversație ca pe Telegram și vocal;
                 disponibilă din orice ecran

 Setări          Nume, voce, limite de cost, integrări, backup

Pe telefon: bară de jos cu 4–5 intrări și un buton global de adăugare rapidă (cheltuială,
intrare de jurnal, angajament). Pe desktop: navigație laterală și comandă rapidă cu
tastatura.

Proces obligatoriu: întâi un DESIGN.md (culori cu rol, tipografie, spațiere, componente,
ambele teme), apoi construcție, apoi capturi de ecran pe mobil și desktop, critică și
îmbunătățiri. Folosește skill-urile de design web disponibile.

Plan pe etape
Nouă etape, în ordinea priorităților. Fiecare se termină cu ceva care merge, testat și salvat
în git.

 Etapă               Ce se construiește                           E gata când

 0. Fundație         ARCHITECTURE, PLAN,                          Proiectul pornește local cu o
                     DESIGN.md; schelet backend +                 comandă și testele trec
                     web; config, teste, simulatoare
 Etapă              Ce se construiește                    E gata când

 1. Date            Schema DB; modulele Bani și Jurnal    Totalurile de bani și numărul de
                    (API); migrarea din chronos_data      intrări de jurnal se potrivesc cu
                    cu raport                             sursa

 2. Creier +        Agentul Claude (Agent SDK) cu         „Am dat 45 de lei pe filament” pe
 Telegram           unelte pentru bani și jurnal; botul   Telegram creează tranzacția
                    Telegram; memoria în vault            corectă

 3. Angajamente     Modelul, mașina de stări,             Un angajament ignorat chiar îi
                    programatorul, escaladarea,           scrie lui Sergiu și negociază o oră
                    ritualurile de seară și dimineață,    nouă
                    raportul săptămânal

 4. Web             PWA: Azi, Bani, Jurnal,               Capturile de ecran trec de critica
                    Angajamente, Chat, login              de design pe mobil și desktop

 5. Casă + rutine   WLED, Home Assistant, muzica          „Fă-mi trezirea la 7” creează
                    (Music Assistant + rezerva veche),    rutina; simularea ei aprinde LED-
                    transport; rutine create prin         urile treptat și pornește muzica
                    conversație

 6. Mese +          Poze de mese cu estimare, ținta       O poză pe Telegram apare în
 sănătate           zilnică, greutate                     totalul zilei

 7. Voce            Wake word, sesiune realtime,          Merge cap-coadă pe Pi sau în
                     ask_brain , protecție la ecou,       simulator, cu aceleași unelte
                    limită de cost

 8. Dev + livrare   Modul dev cu branch, teste,           Sergiu poate instala pe Pi urmând
                    aprobare și rollback; instalare Pi;   doar HANDOFF.md
                    backup; HANDOFF.md

Reguli pentru agentul care construiește
 1. Citește tot acest document înainte de cod. Proiectul vechi e doar pentru a înțelege ce
    făcea.
 2. Lucrează autonom; nu pune întrebări. Ipotezele intră în DECISIONS.md.
 3. Commit după fiecare pas funcțional; PROGRESS.md mereu la zi, ca o sesiune nouă să
    continue de unde ai rămas.
 4. Datele personale nu intră niciodată în git. Migrarea nu modifică sursa.
 5. Totul se poate testa fără hardware, cu simulatoare.
 6. Fiecare acțiune din UI există și ca unealtă pentru agent, și invers.
 7. Prompturile agentului stau în fișiere separate, în română, cu tonul unui prieten direct
   și cald, nu al unui robot de suport.
 8. Costurile variabile (voce, TTS) au limită zilnică configurabilă și se afișează în Setări.
 9. Când ceva extern nu se poate verifica (de exemplu un API), scrie adaptorul cu un
    simulator și notează ce trebuie testat pe hardware real.
10. La final: HANDOFF.md în română, cu instalare pas cu pas, chei necesare și ce urmează.

Întrebări deschise
Până răspunde Sergiu, agentul folosește varianta din paranteză.

   Numele final și wake word-ul (Kairo).
   Ce plan Claude are (Pro sau Max). Contează pentru câte mesaje proactive și analize
   pe zi se permit (presupunem Pro: agent economic, rezumate scurte).
   Modelul realtime pentru voce (Gemini Live; schimbabil din config).
   Unde se face backup-ul (disc local + opțiune cloud, configurată ulterior).
   Ce model de Raspberry Pi și ce microfon (Pi 5 cu 8 GB; PS3 Eye până la un microfon cu
   anulare de ecou).
   Music Assistant e deja instalat în Home Assistant? (Nu; HANDOFF explică instalarea,
   iar rezerva veche funcționează imediat.)

Surse
   Anthropic: Agent SDK cu planul Claude (actualizat 7 oct. 2026)
   Claude Code: legal și autentificare
   Claude Code Channels (Telegram)
   Gemini Live API: prețuri și modele retrase
   OpenAI: noile modele realtime (mai 2026)
   Inworld Realtime API
   Porcupine wake word
   Home Assistant despre wake word
   Porcupine: discuția despre planul gratuit
   Raspberry Pi 5 și voce locală în 2026
Music Assistant 2.7
Dispozitivele Google Cast dispărute din Spotify Connect (mai 2026)
Comparație API-uri TTS 2026
TTS pentru voce în timp real (Inworld, 2026)
Proiectul vechi: paznic_project

```
