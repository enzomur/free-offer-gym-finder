# Manhattan Free Gym Class Finder

A full-stack web application that discovers gyms in Manhattan via Google Places API, scrapes their websites to detect "free first class" offers, and presents results in a filterable UI with an interactive map.

![Dark themed UI with neon green accents](https://img.shields.io/badge/theme-dark%20mode-0d0d0d) ![Python](https://img.shields.io/badge/python-3.9+-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.109-green)

## Features

- **Gym Discovery**: Searches Google Places API for gyms, yoga studios, pilates, boxing, CrossFit, and fitness studios in Manhattan
- **Smart Detection**: Crawls gym websites and uses regex patterns to detect "free first class" offers with confidence levels (high/medium/low)
- **Interactive Map**: Leaflet.js map with color-coded markers (green = free offer, yellow = maybe, gray = none)
- **Filterable Results**: Filter by gym type, minimum rating, and free offers only
- **Respectful Crawling**: Honors robots.txt, implements rate limiting, and uses Playwright for JavaScript-rendered sites

## Tech Stack

- **Backend**: FastAPI, Python 3.9+, Playwright, aiosqlite, BeautifulSoup4
- **Frontend**: Vanilla JS (ES6), Leaflet.js, CSS3 with dark theme
- **Database**: SQLite (local cache with 7-day TTL)

## Quick Start

### Prerequisites

- Python 3.9+
- Node.js (for frontend dev server)
- Google Places API key

### Backend Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

### Configure API Key

```bash
cp .env.example .env
# Edit .env and add your GOOGLE_PLACES_API_KEY
```

To get a Google Places API key:
1. Go to https://console.cloud.google.com/
2. Create or select a project
3. Enable "Places API" from APIs & Services > Library
4. Go to APIs & Services > Credentials
5. Click "Create Credentials" > "API Key"

### Start the Backend

```bash
cd backend
source venv/bin/activate
python -m uvicorn main:app --port 8000
```

### Start the Frontend

```bash
cd frontend
npx serve . -p 3000
```

Open http://localhost:3000 and click "Refresh Data" to populate the map.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/gyms` | List all cached gyms (supports `free_only`, `gym_type`, `min_rating` query params) |
| GET | `/api/gyms/{place_id}` | Get single gym details |
| POST | `/api/refresh` | Trigger background re-scrape |
| GET | `/api/status` | Check scrape job progress |

## Project Structure

```
nycfreegymfinder/
├── backend/
│   ├── main.py               # FastAPI app with endpoints
│   ├── models.py             # Pydantic data models
│   ├── cache.py              # SQLite cache layer
│   ├── requirements.txt      # Python dependencies
│   └── scraper/
│       ├── places.py         # Google Places API integration
│       ├── crawler.py        # Playwright web crawler
│       └── detector.py       # Free offer regex detection
├── frontend/
│   ├── index.html            # Main HTML with Leaflet map
│   ├── styles.css            # Dark theme styles
│   └── app.js                # Vanilla JS app logic
├── .env.example              # Environment variable template
└── .gitignore
```

## Detection Strategy

The detector uses regex patterns to find free class offers:

**High Confidence:**
- "free first/intro/trial class"
- "first class free"
- "complimentary first class"

**Medium Confidence:**
- "free trial"
- "try a class free"
- "new member special"

**Low Confidence:**
- "no commitment"
- "get started free"

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GOOGLE_PLACES_API_KEY` | Yes | - | Your Google Places API key |
| `DATABASE_PATH` | No | `./gyms.db` | SQLite database path |
| `CACHE_TTL_DAYS` | No | `7` | Cache expiry in days |

## Security Notes

- API keys stored in `.env` only (gitignored)
- CORS restricted to localhost development ports
- Rate limiting: 60 requests/minute on API, 1 req/sec per domain on crawler
- robots.txt respected for all crawling
- No PII collected

## License

MIT
