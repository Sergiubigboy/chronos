# Kairo

Asistent personal care rulează pe un Raspberry Pi. Îl folosești prin Telegram, prin voce în cameră și printr-un site care merge pe telefon. Are un singur creier (Claude), o singură memorie și un singur set de unelte: bani, jurnal, planuri care se completează din ce spui, obiceiuri învățate singur, negociere, lumini, muzică, autobuze și vreme.

- **Instalare pe Pi și chei:** [docs/HANDOFF.md](docs/HANDOFF.md)
- **Cum e construit:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/DECISIONS.md](docs/DECISIONS.md) · [docs/DESIGN.md](docs/DESIGN.md)
- **Stadiu:** [PROGRESS.md](PROGRESS.md)

## Local, fără hardware

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
(cd web && npm ci && npm run build)
make demo          # date inventate, http://localhost:8420, PIN 0000
make test
```

Fără `.env`, toate integrările (LED-uri, Home Assistant, muzică, voce) rulează pe simulatoare. Datele personale stau în `data/`, care nu intră în git. Secretele stau doar în `.env` (vezi `.env.example`).
