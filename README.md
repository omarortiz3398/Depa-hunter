# 🏠 depa-hunter

> AI-powered apartment hunter for Mexico City — scrapes listings, ranks them with Gemini AI, and delivers a curated shortlist directly to your Telegram.

Built to solve a real problem: finding apartments in CDMX without guarantor (*aval*) requirements, in specific neighborhoods, under a set budget — without manually browsing multiple sites every day.

---

## What it does

1. **Scrapes** apartment listings from [Homie.mx](https://homie.mx) (Inmuebles24 coming soon) using Playwright for full JS rendering
2. **Filters** by zone (alcaldía or colonia), price range, and bedroom count
3. **Ranks** the best matches using Gemini 2.5 Flash — analyzing price-to-value, location quality, and listing completeness
4. **Deduplicates** against a local SQLite database so you only see listings you haven't seen before
5. **Delivers** a formatted HTML report directly to your Telegram chat

---

## Tech stack

| Layer | Tool |
|---|---|
| Scraping | Python 3.12 + [Playwright](https://playwright.dev/python/) (headless Chromium) |
| AI Ranking | [Gemini 2.5 Flash](https://ai.google.dev/) API |
| Storage | SQLite (deduplication) |
| Delivery | Telegram Bot API |
| Config | YAML |

---

## Project structure

```
depa-hunter/
├── main.py                  # Orchestrator — runs the full pipeline
├── config.yaml              # Your local config (gitignored — see config.example.yaml)
├── config.example.yaml      # Template — copy this to config.yaml
├── requirements.txt
│
├── scrapers/
│   ├── homie.py             # Homie.mx scraper (Playwright, full pagination)
│   └── inmuebles24.py       # Coming soon
│
├── core/
│   ├── database.py          # SQLite init & helpers
│   ├── deduplicator.py      # Filter already-seen listings
│   └── geo_filter.py        # Zone-based text matching (alcaldía / colonia)
│
├── ai/
│   └── analyzer.py          # Gemini ranking engine with cost cap
│
├── reporter/
│   └── telegram_sender.py   # HTML report builder + Telegram delivery
│
└── data/
    └── depas.db             # Auto-created on first run
```

---

## Setup

```bash
# 1. Clone
git clone https://github.com/YOUR_USERNAME/depa-hunter.git
cd depa-hunter

# 2. Create virtual environment
python3.12 -m venv venv
source venv/bin/activate      # macOS/Linux
# venv\Scripts\activate       # Windows

# 3. Install dependencies
pip install -r requirements.txt
playwright install chromium

# 4. Configure
cp config.example.yaml config.yaml
# Edit config.yaml with your API keys, budget, and zones
```

---

## Usage

```bash
python3 main.py
```

You'll be prompted to enter zones on each run (or press Enter to reuse saved ones):

```
──────────────────────────────────────────────────
🏠  depa-hunter · ¿Dónde buscamos hoy?
──────────────────────────────────────────────────
Zonas guardadas : Azcapotzalco, Miguel Hidalgo
Ejemplos        : Azcapotzalco, Miguel Hidalgo, San Pedro de los Pinos
Escribe zonas separadas por coma (Enter = usar guardadas):
```

The scraper runs, Gemini ranks the top results, and a formatted report lands in your Telegram.

---

## Configuration

Copy `config.example.yaml` → `config.yaml` and fill in your values:

```yaml
location:
  zonas: []              # Set interactively at runtime, or pre-fill here
  precio_min: 0          # MXN/month minimum
  precio_max: 16000      # MXN/month maximum
  recamaras_min: 1       # Minimum bedrooms

report:
  top_n: 10              # Number of results in the report

scrapers:
  - homie                # List of active scrapers

ai:
  model: gemini-2.5-flash
  api_key: "YOUR_GEMINI_API_KEY"
  costo_limite_usd: 5.0  # Cost cap per run (safety limit)

telegram:
  token: "YOUR_TELEGRAM_BOT_TOKEN"
  chat_id: "YOUR_CHAT_ID"

database:
  path: "data/depas.db"
```

**Getting a Telegram bot:** Talk to [@BotFather](https://t.me/BotFather) on Telegram → `/newbot` → copy the token. Send a message to your bot, then visit `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat_id`.

**Getting a Gemini API key:** [Google AI Studio](https://aistudio.google.com/app/apikey) — free tier available.

---

## Supported zones

Any alcaldía or colonia in CDMX works. The scraper normalizes accents, spaces, and hyphens automatically.

**Alcaldías:** Álvaro Obregón, Azcapotzalco, Benito Juárez, Coyoacán, Cuajimalpa de Morelos, Cuauhtémoc, Gustavo A. Madero, Iztacalco, Iztapalapa, La Magdalena Contreras, Miguel Hidalgo, Milpa Alta, Tláhuac, Tlalpan, Venustiano Carranza, Xochimilco

**Colonias:** Any CDMX colonia (e.g. `Roma Norte`, `San Pedro de los Pinos`, `Polanco`, `Narvarte`)

---

## Roadmap

- [x] Homie.mx scraper with full pagination
- [x] Gemini AI ranking with cost cap
- [x] SQLite deduplication
- [x] Telegram HTML report delivery
- [x] Zone-based geographic filtering
- [ ] Inmuebles24 scraper
- [ ] Automated daily runs (cron / launchd)
- [ ] Multi-city support

---

## Why I built this

Apartment hunting in CDMX is tedious — most platforms require an *aval* (Mexican guarantor) and bury the best listings under dozens of irrelevant results. I wanted a tool that surfaces only relevant options in zones I actually care about, under my budget, ranked by AI — delivered automatically without opening a browser.

So I built it.

---

*Built with Python · Gemini API · Playwright · Telegram · Mexico City*
