# Sellit Competitor Price Tracker — System Architecture

## 1. High-Level System Overview

The **Sellit Competitor Price Tracker** consists of three decoupled applications sharing a single **MongoDB Atlas** cluster:

1. **Frontend (`frontend/`)** — React + Vite + Tailwind CSS Admin Dashboard deployed on **Vercel**.
2. **Backend (`backend/`)** — Node.js + Express REST API and ExcelJS/CSV exporter deployed on **Render (Web Service)**.
3. **Crawler (`crawler/`)** — Python + Playwright + APScheduler persistent worker deployed on **Render (Background Worker)**.

```text
+------------------------------+         HTTPS REST JSON / Files         +------------------------------+
|  Frontend Admin Dashboard    | --------------------------------------> |  Backend API Service         |
|  React + Vite + Tailwind CSS | <-------------------------------------- |  Node.js + Express + ExcelJS |
|  Hosted on Vercel            |                                         |  Hosted on Render Web        |
+------------------------------+                                         +--------------+---------------+
                                                                                        |
                                                                           Mongoose / TLS (SRV)
                                                                                        |
                                                                                        v
+------------------------------+         PyMongo / TLS (SRV)             +------------------------------+
|  Crawler Worker              | --------------------------------------> |  MongoDB Atlas               |
|  Python + Playwright         | <-------------------------------------- |  - latest_prices             |
|  APScheduler (9AM / 9PM IST) |   Polls crawl_jobs & writes observations|  - price_history             |
|  Hosted on Render Worker     |                                         |  - crawl_runs & crawl_jobs   |
+------------------------------+                                         +------------------------------+
```

---

## 2. Module Responsibilities

### Frontend (`frontend/src/`)
- `components/` — Reusable UI elements (KPI cards, comparison table, status badges for `EXTRA_QUESTION_STOPPED`, price trend chart, export buttons, crawl trigger button).
- `pages/` — Route-level views (Dashboard Overview, Price Comparisons, Price History Explorer, Crawl Logs & Safety Audit).
- `layouts/` — Shell layout (sidebar navigation, top status bar showing active crawl status and last sync timestamp).
- `services/` — Typed/structured HTTP API client wrappers (`apiClient.js`, `pricesService.js`, `crawlerService.js`, `exportService.js`).
- `hooks/` — Custom React hooks (`usePrices`, `useDashboardSummary`, `useCrawlPolling`, `useDebounce`).
- `utils/` — Formatters for INR currency (`₹`), IST date/time display, status badge color mapping, and delta calculations.

### Backend (`backend/src/`)
- `config/` — Environment validation, MongoDB Atlas connection manager, CORS allowlist, and logger setup.
- `models/` — Mongoose schemas (`LatestPrice`, `PriceHistory`, `CrawlRun`, `CrawlJob`).
- `controllers/` — HTTP request parsing, query building, response formatting, and export streaming.
- `routes/` — Express routers (`/api/health`, `/api/dashboard`, `/api/prices`, `/api/history`, `/api/exports`, `/api/crawler`).
- `middleware/` — Admin API key verification (`X-Admin-Key`), request ID injection, centralized error handler, and rate limiting.
- `services/` — Business logic separated from HTTP layer (comparison aggregation, ExcelJS workbook generation, CSV formatting, crawl job creation with duplicate-run guard).

### Crawler (`crawler/`)
- `browser/` — Playwright browser lifecycle manager (headless/headed toggle, realistic viewport/user-agent, timeout configuration, trace/screenshot capture on failure, clean teardown).
- `navigation/` — Strict UI-driven navigation helpers (open competitor homepage → locate and click visible Sell Now / Sell Old Phone controls → handle city/modal prompts only if non-condition UI gates).
- `discovery/` — Discovers all visible brands, models under each brand, and storage variants under each model from the live DOM (never hardcoding or guessing URLs).
- `extraction/` — Reads strictly the displayed "Up To" price, normalizes currency text to integer INR, and captures `source_url` and UTC timestamp.
- `validation/` — **Safety Gatekeeper**: inspects DOM after Brand → Model → Storage selection. If any condition, display, battery, functionality, bill, invoice, or warranty question appears, aborts that product immediately with `EXTRA_QUESTION_STOPPED`. Also detects CAPTCHA/login/anti-bot blocks (`SKIPPED_BLOCKED`).
- `database/` — PyMongo Atlas client, schema index bootstrapper, atomic `crawl_jobs` claimer, `latest_prices` upserter, `price_history` append writer, and `crawl_runs` telemetry updater.
- `scheduling/` — APScheduler (`BlockingScheduler` / `BackgroundScheduler`) configured in `Asia/Kolkata` for `09:00` and `21:00` IST, plus a lightweight poll loop checking `crawl_jobs` for manual triggers.
- `competitors/` — Competitor-specific adapters implementing a common interface (`BaseCompetitorAdapter`), starting with `CashifyAdapter` (`https://www.cashify.in/`) and extensible to future competitors.
- `logging/` — Structured JSON logger with run correlation IDs (`crawl_run_id`), rotating log files, and secret redaction.
- `tests/` — Unit and integration tests (price text parsing, safety question detector, DB repository mocks, Playwright DOM fixture tests).

---

## 3. Core Architectural Flows

### 3.1 How the Frontend Communicates with the Backend
- The React + Vite SPA communicates exclusively with the Node.js + Express backend over **HTTPS REST APIs** (`VITE_API_BASE_URL`).
- Read endpoints (`GET /api/dashboard/summary`, `GET /api/prices`, `GET /api/prices/compare`, `GET /api/history`, `GET /api/crawler/runs`) return structured JSON envelopes `{ success, data }`.
- File downloads (`GET /api/exports/excel`, `GET /api/exports/csv`) stream binary `.xlsx` (via ExcelJS) or `.csv` directly from Express using `Content-Disposition: attachment`.
- State-changing endpoints (`POST /api/crawler/trigger`) include an `X-Admin-Key` header verified by Express middleware.
- When a manual crawl is triggered, the frontend receives `202 Accepted` with a `job_id` and uses a polling hook (`useCrawlPolling`) against `GET /api/crawler/jobs/:jobId` every 5 seconds until completion, then refreshes dashboard metrics.
- The frontend **never** connects directly to MongoDB Atlas or the Python crawler.

### 3.2 How the Backend Communicates with MongoDB
- The Express backend connects to **MongoDB Atlas** using **Mongoose** over TLS (`mongodb+srv://...` stored in `MONGODB_URI`).
- Connection pooling is initialized once at startup in `backend/src/config/db.js` with retry logic and graceful shutdown on `SIGINT`/`SIGTERM`.
- The backend performs **read-heavy queries** on `latest_prices`, `price_history`, and `crawl_runs`, and writes **only** to `crawl_jobs` when an admin triggers a manual crawl.
- Backend enforces server-side pagination (`page`, `limit`), indexed filtering (`brand`, `competitor_name`, `status`), and MongoDB aggregation pipelines for cross-competitor comparisons.

### 3.3 How the Crawler Communicates with MongoDB
- The Python worker connects to the same **MongoDB Atlas** cluster using **PyMongo** (`MONGODB_URI`).
- On worker startup, `database/indexes.py` ensures all required indexes exist (`latest_prices` unique compound key, `price_history` time-series indexes, `crawl_jobs` status index).
- During a crawl:
  1. Creates a `crawl_runs` document (`status: "RUNNING"`).
  2. For each `(brand, model, storage)` variant:
     - Appends an immutable record to `price_history`.
     - Atomically upserts the matching record in `latest_prices` keyed by `(competitor_name, brand, model, storage)`.
     - Increments counters on the active `crawl_runs` document (`success_count`, `extra_question_stopped_count`, etc.).
  3. Finalizes `crawl_runs` with `finished_at`, `duration_seconds`, and final status.
- For manual triggers, the worker polls `crawl_jobs` using atomic `find_one_and_update({ status: "PENDING" }, { $set: { status: "RUNNING", claimed_at: now } })` to guarantee only one crawl executes at a time.

### 3.4 How Scheduled Crawling Works
- **APScheduler** runs inside the persistent Python worker process using `timezone="Asia/Kolkata"` (`pytz` / `zoneinfo`).
- A `CronTrigger(hour="9,21", minute="0", timezone="Asia/Kolkata")` schedules executions at **9:00 AM IST** and **9:00 PM IST** every day, with `max_instances=1` and `coalesce=True` to prevent overlapping runs.
- Simultaneously, a lightweight interval job (every 15 seconds) checks `crawl_jobs` for `PENDING` manual triggers from the Admin Dashboard.
- A shared process lock (`threading.Lock`) ensures a scheduled 9:00 AM/PM crawl and a manual crawl never run concurrently in the same browser pool; if a crawl is already active, the second request waits or returns cleanly.

### 3.5 How Price History Works
- `latest_prices` holds only the **most recent** scan per `(competitor_name, brand, model, storage)` so dashboard tables and exports stay fast and constant-size.
- `price_history` is **append-only**: every scheduled and manual run inserts a new timestamped document linked to `crawl_run_id`.
- Even if a price does not change between 9:00 AM and 9:00 PM, recording the timestamped observation proves the price was verified at that run.
- When `EXTRA_QUESTION_STOPPED` occurs, `price_history` records `status: "EXTRA_QUESTION_STOPPED"` with `up_to_price: null` so audits show exactly when and why a device stopped, without erasing earlier valid historical points in charts.

### 3.6 How Errors Are Handled
- **Crawler Level (Per-Variant Isolation):**
  - Individual model/storage failures (timeout, stale element, unexpected layout) are caught inside the variant try/except block, logged with structured context (`brand`, `model`, `storage`, `source_url`), saved as `FAILED` in MongoDB, and the crawler continues to the next variant.
  - **Safety Stops (`EXTRA_QUESTION_STOPPED`):** Detected by `validation/` rules; treated as a clean safety stop—never retried by clicking condition answers.
  - **Anti-Bot / CAPTCHA (`SKIPPED_BLOCKED`):** If CAPTCHA, Cloudflare challenge, or login wall is detected, the crawler logs the incident, marks `ABORTED_BLOCKED` / `SKIPPED_BLOCKED`, and halts further navigation respectfully.
  - **Rate Limiting:** Configurable random delays (`ACTION_DELAY_MIN_MS`–`ACTION_DELAY_MAX_MS`) between UI actions and bounded retries with exponential backoff only for transient network errors.
- **Backend Level:**
  - Centralized Express error middleware maps validation errors (`400`), auth failures (`401`), active-crawl conflicts (`409`), and database failures (`500`/`503`) to a consistent JSON error envelope with `request_id`.
- **Frontend Level:**
  - API service interceptor normalizes HTTP errors; React UI displays dismissible alert banners, empty states, and retry actions without crashing the dashboard.

### 3.7 How All Three Applications Will Be Deployed
1. **MongoDB Atlas (Database):**
   - Managed M0/M10 cluster in `ap-south-1` (Mumbai) for low latency to India targets and IST operations.
   - Network access restricted to Render outbound IPs (or VPC peering / Atlas TLS credentials).
2. **Frontend on Vercel:**
   - Root directory: `frontend`
   - Build command: `npm run build` (`vite build`)
   - Output directory: `dist`
   - Environment variable: `VITE_API_BASE_URL=https://<render-backend>.onrender.com/api`
3. **Backend on Render (Web Service):**
   - Root directory: `backend`
   - Build command: `npm install`
   - Start command: `node src/server.js`
   - Environment variables: `MONGODB_URI`, `CORS_ORIGINS=https://<vercel-app>.vercel.app`, `ADMIN_API_KEY`, `PORT`.
4. **Crawler on Render (Background Worker):**
   - Root directory: `crawler`
   - Build command: `pip install -r requirements.txt && playwright install chromium && playwright install-deps chromium` (or Docker-based Playwright image `mcr.microsoft.com/playwright/python` on Render for guaranteed system libs).
   - Start command: `python -m scheduling.worker`
   - Environment variables: `MONGODB_URI`, `HEADLESS=true`, `TIMEZONE=Asia/Kolkata`.
   - *Note:* Render's always-on Background Worker ensures APScheduler stays alive 24/7 for 9:00 AM / 9:00 PM IST runs and manual job polling. (Free-tier web services sleep after 15 min inactivity, so an always-on worker or Docker worker is required for reliable scheduled crawling.)

---

## 4. End-to-End Data Flow

```text
1. [Scheduler / Admin Click]
   └─► Admin clicks "Run Crawler" -> POST /api/crawler/trigger -> inserts crawl_jobs (PENDING)
       OR APScheduler fires at 09:00 / 21:00 IST.

2. [Crawler Worker Execution]
   └─► Creates crawl_runs (RUNNING)
   └─► Playwright opens https://www.cashify.in/
   └─► Clicks visible "Sell Old Phone" UI control
   └─► Discovers all Brands -> Models -> Storage variants via UI
   └─► Safety Validation checks for extra questions:
       ├─► Extra question found? -> STOP immediately -> save EXTRA_QUESTION_STOPPED
       └─► "Up To" price visible? -> Extract INR price + URL + timestamp
   └─► Writes to price_history (insert) & latest_prices (upsert)
   └─► Updates crawl_runs (COMPLETED) & crawl_jobs (COMPLETED)

3. [Dashboard Consumption & Export]
   └─► Frontend calls GET /api/prices, GET /api/history, GET /api/dashboard/summary
   └─► Admin clicks Export Excel / CSV -> GET /api/exports/excel or /csv -> downloads report
```

---

## 5. Development Order (Step-by-Step Build Plan)

1. **Step 1 (Complete — Architecture & Scaffolding):** Folder structure, environment templates, database schema, API contracts, architecture docs.
2. **Step 2 (Crawler Foundation):** Python virtual environment, `requirements.txt`, config loader, structured JSON logging, MongoDB Atlas connection + index creation + unit tests.
3. **Step 3 (Live DOM Inspection — Zero Guessing):** Playwright inspection script to open `https://www.cashify.in/` and `https://sellit.co.in/` and capture verified selectors, DOM hierarchy, and screenshots/traces before writing scraping rules.
4. **Step 4 (Cashify UI Flow Crawler & Safety Engine):** Implement `browser/`, `navigation/`, `discovery/`, `validation/` (`EXTRA_QUESTION_STOPPED` guard), `extraction/`, and `competitors/cashify.py`, tested against live Cashify flows on a controlled sample and then full catalog.
5. **Step 5 (APScheduler & Job Queue Worker):** Implement `scheduling/` for 9:00 AM / 9:00 PM IST cron jobs and `crawl_jobs` polling.
6. **Step 6 (Node.js + Express Backend API):** Implement `config/`, `models/`, `services/`, `controllers/`, `routes/`, `middleware/`, and ExcelJS + CSV exports; test every endpoint.
7. **Step 7 (React + Vite + Tailwind Frontend):** Build `layouts/`, `services/`, `hooks/`, `components/`, and `pages/` wired to the Express API; test UI flows, charts, exports, and manual trigger.
8. **Step 8 (Deployment & End-to-End QA):** Docker/Render configuration for Playwright worker, Render config for Express backend, Vercel config for React frontend, and full end-to-end verification.
