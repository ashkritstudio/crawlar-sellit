# Sellit Competitor Price Tracker — Production Deployment & Operations Runbook

## 1. Production Architecture

- **Frontend (Vercel):** React + Vite + Tailwind CSS (`sellit-price-tracker/frontend`)
- **Backend API (Render Web Service):** Node.js >=20 + Express + Mongoose + ExcelJS (`sellit-price-tracker/backend`)
- **Persistent Crawler Worker (Render Background Worker - Docker):** Python 3 + Playwright Chromium + APScheduler (`sellit-price-tracker/crawler`)
- **Database (MongoDB Atlas):** Dedicated M10+ (or M0/M2 for staging) cluster with TLS & IP allowlist

---

## 2. Production Environment Variable Checklist

### Backend (Render Web Service)
| Variable | Required | Example / Notes |
|---|---|---|
| `NODE_ENV` | Yes | `production` |
| `PORT` | Yes | `5000` (or Render-assigned port) |
| `MONGODB_URI` | Yes | `mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority` |
| `MONGODB_DB_NAME` | Yes | `sellit_price_tracker` |
| `CORS_ORIGINS` | Yes | Exact Vercel origin(s), e.g. `https://tracker.sellit.co.in` (wildcards `*` rejected in prod) |
| `JWT_SECRET` | Yes | 32+ char cryptographically random secret |
| `JWT_EXPIRES_IN` | Yes | `12h` |
| `ADMIN_SEED_NAME` | Seed only | `Sellit Admin` |
| `ADMIN_SEED_EMAIL` | Seed only | `admin@sellit.co.in` |
| `ADMIN_SEED_PASSWORD` | Seed only | Strong 12+ char password |
| `LOG_LEVEL` | Yes | `info` |

### Persistent Crawler Worker (Render Background Worker)
| Variable | Required | Example / Notes |
|---|---|---|
| `COMPETITOR_NAME` | Yes | `Cashify` |
| `COMPETITOR_URL` | Yes | `https://www.cashify.in/` |
| `MONGODB_URI` | Yes | Same Atlas cluster URI (least-privilege read/write DB user recommended) |
| `MONGODB_DB_NAME` | Yes | `sellit_price_tracker` |
| `HEADLESS` | Yes | `true` |
| `CRAWL_TIMEZONE` | Yes | `Asia/Kolkata` |
| `CRAWL_SCHEDULE_HOURS` | Yes | `9,21` |
| `CRAWL_SCHEDULE_MINUTE` | Yes | `0` |
| `ACTION_DELAY_MIN_MS` | Yes | `800` |
| `ACTION_DELAY_MAX_MS` | Yes | `1500` |
| `WORKER_POLL_INTERVAL_SECONDS` | Yes | `5` |
| `WORKER_LEASE_SECONDS` | Yes | `120` |
| `AUTO_DISCOVER_ON_EMPTY` | Yes | `true` |
| `ENABLE_TRACING` | Recommended | `false` (enable temporarily when debugging selectors) |
| `SCREENSHOT_ON_ERROR` | Yes | `true` |

### Frontend (Vercel Project Settings)
| Variable | Required | Example / Notes |
|---|---|---|
| `VITE_API_BASE_URL` | Yes | `https://<render-backend-service>.onrender.com/api` |

> **Security Rule:** Never commit `.env` files to Git. Only `.env.example` templates are committed.

---

## 3. Build & Start Commands

| Service | Root Directory | Build Command | Start Command |
|---|---|---|---|
| **Frontend (Vercel)** | `sellit-price-tracker/frontend` | `npm ci && npm run build` (Output: `dist`) | Managed static CDN + `vercel.json` SPA rewrites |
| **Backend (Render Web Service)** | `sellit-price-tracker/backend` | `npm ci` | `npm start` |
| **Crawler Worker (Render Background Worker - Docker)** | `sellit-price-tracker/crawler` | Docker (`crawler/Dockerfile`) | `python worker.py` |

*(If deploying the crawler on a Render Python native worker instead of Docker, use Build Command `pip install -r requirements.txt && playwright install chromium && playwright install-deps chromium` and Start Command `python worker.py`.)*

---

## 4. Step-by-Step Deployment Instructions

1. **MongoDB Atlas**
   - Create a cluster in `ap-south-1` (Mumbai) for lowest latency to India (`Cashify` + `Asia/Kolkata`).
   - Create a database user with `readWrite` permissions strictly on `sellit_price_tracker`.
   - Restrict Network Access IP list to Render outbound IPs (or configure VPC peering on paid tiers).
2. **Backend (Render Web Service)**
   - Connect repository, set Root Directory `sellit-price-tracker/backend`, configure env vars, and deploy.
   - Run one-time admin seed from Render Shell: `npm run seed:admin`.
   - Verify `GET https://<backend-url>/api/health` returns `200 OK` (`database: "connected"`).
   - Register `Cashify` once via `POST /api/competitors` (or via Admin Dashboard -> Competitor Management).
3. **Frontend (Vercel)**
   - Import repository, set Root Directory `sellit-price-tracker/frontend`, Framework Preset `Vite`.
   - Set `VITE_API_BASE_URL=https://<backend-url>/api`.
   - Deploy and copy the production Vercel origin into Render Backend's `CORS_ORIGINS`.
4. **Crawler Worker (Render Background Worker)**
   - Deploy `sellit-price-tracker/crawler/Dockerfile` as an always-on **Background Worker** (1 instance only; never autoscale > 1 without need — database lease prevents overlaps either way).
   - Verify startup logs show `APScheduler started` with next `09:00:00+05:30` and `21:00:00+05:30` runs.

---

## 5. Health Checks & Monitoring

- **Backend Liveness/Readiness:** `GET /api/health` (configured as `healthCheckPath` in `render.yaml`; returns `200` when Mongoose `readyState === 1`, `503` otherwise).
- **Crawler Worker Liveness:**
  - Check `GET /api/crawler/status` for `activeJob.heartbeatAt` (updated every variant during active crawls) and `recentJobs`.
  - Check structured JSON logs in Render Log Streams (`sellit-backend` & `sellit.crawler.worker`) and `crawl_logs` collection via Admin Dashboard -> Crawler Logs.
- **Alerting Recommendations:**
  - Configure Render Deploy/Health Alerts + UptimeRobot / BetterStack ping on `GET /api/health` every 60s.
  - Alert if no `COMPLETED` crawl job appears within 14 hours or if `ABORTED_BLOCKED` occurs.

---

## 6. MongoDB Atlas Backup Plan

- **Automated Continuous / Cloud Backups:** Enable MongoDB Atlas Cloud Backup (daily snapshots with 7-day retention + Point-in-Time Restore on M10+ clusters).
- **Pre-Release Logical Dump:** Before schema or migration changes, run:
  ```bash
  mongodump --uri="$MONGODB_URI" --db=sellit_price_tracker --archive=sellit-backup-$(date +%F).gz --gzip
  ```
- **Restore Verification:** Periodically test `mongorestore --gzip --archive=...` against a staging database to verify RPO/RTO.

---

## 7. Rollback Plan

1. **Frontend (Vercel):** Instant 1-click rollback to previous immutable deployment in Vercel Dashboard -> Deployments -> Promote to Production.
2. **Backend (Render):** Render Dashboard -> Manual Deploy -> Roll back to previous verified Git commit / build image.
3. **Crawler Worker (Render):**
   - If a crawler bug occurs mid-run, trigger **Pause** or **Cancel Safely** in Admin Dashboard -> Crawler Jobs (or `POST /api/crawler/cancel`).
   - Roll back the Render Background Worker to the previous Docker image; checkpoint recovery ensures any interrupted `RUNNING` job resumes cleanly without corrupting historical prices.
4. **Database:** Because `price_history` is append-only and failed scans never overwrite `uptoPrice`, application rollbacks require no destructive schema rollback. For catastrophic data corruption, restore from the latest MongoDB Atlas snapshot.
