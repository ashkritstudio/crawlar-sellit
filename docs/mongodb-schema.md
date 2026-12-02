# Sellit Competitor Price Tracker — Database Design Proposal (MongoDB Atlas)

Database Name: `sellit_price_tracker` (configurable via `MONGODB_DB_NAME`)

## Design Principles

- **Separation of Current Snapshot vs. Historical Ledger:** `latest_prices` stores one authoritative latest document per `(competitor_name, brand, model, storage)` for low-latency dashboard queries and exports. `price_history` is strictly append-only so every price fluctuation across runs is preserved.
- **Explicit Safety Auditability:** Every scan outcome—including `EXTRA_QUESTION_STOPPED`—is persisted with status, reason, timestamp, and `source_url`, never silently dropped.
- **Database-Backed Job Coordination:** `crawl_jobs` decouples the Render Web Service (Node.js) from the Render Background Worker (Python + Playwright), allowing manual crawl triggers from the dashboard without exposing inbound ports on the crawler worker.

---

## Collection 1: `latest_prices`

Authoritative latest state for every `(competitor_name, brand, model, storage)` combination. Updated via atomic `upsert` at the end of each variant scan.

```json
{
  "_id": "ObjectId('6746e0a1b2c3d4e5f6000001')",
  "competitor_name": "Cashify",
  "source_type": "competitor",
  "brand": "Apple",
  "model": "iPhone 14",
  "storage": "128 GB",
  "normalized_key": "apple|iphone 14|128gb",
  "up_to_price": 32500,
  "raw_price_text": "₹32,500",
  "currency": "INR",
  "status": "SUCCESS",
  "status_reason": null,
  "source_url": "https://www.cashify.in/sell-old-mobile-phones/used-apple-iphone-14",
  "crawl_run_id": "ObjectId('6746e000b2c3d4e5f6000010')",
  "scraped_at": "2026-11-27T03:30:12.400Z",
  "updated_at": "2026-11-27T03:30:12.400Z"
}
```

### Status Enum
| Status | Meaning |
| --- | --- |
| `SUCCESS` | Reached the "Up To" price screen via Brand → Model → Storage with no extra condition questions. |
| `EXTRA_QUESTION_STOPPED` | Additional question detected after Brand/Model/Storage (condition, display, battery, functionality, bill, invoice, warranty, etc.). Scan stopped immediately. |
| `PRICE_NOT_FOUND` | Selection completed without extra questions, but no valid "Up To" price element was rendered. |
| `SKIPPED_BLOCKED` | CAPTCHA, login gate, or anti-bot block encountered. Stopped cleanly without bypass. |
| `FAILED` | Unhandled timeout, navigation failure, or DOM mismatch during the variant flow. |

### Indexes
- `{ competitor_name: 1, brand: 1, model: 1, storage: 1 }` — **Unique**
- `{ normalized_key: 1, competitor_name: 1 }`
- `{ brand: 1, model: 1, storage: 1 }`
- `{ status: 1, scraped_at: -1 }`
- `{ scraped_at: -1 }`

---

## Collection 2: `price_history`

Append-only ledger storing every price observation across all scheduled (9:00 AM / 9:00 PM IST) and manual crawl runs.

```json
{
  "_id": "ObjectId('6746e0a1b2c3d4e5f6000002')",
  "competitor_name": "Cashify",
  "source_type": "competitor",
  "brand": "Apple",
  "model": "iPhone 14",
  "storage": "128 GB",
  "normalized_key": "apple|iphone 14|128gb",
  "up_to_price": 32500,
  "raw_price_text": "₹32,500",
  "currency": "INR",
  "status": "SUCCESS",
  "status_reason": null,
  "source_url": "https://www.cashify.in/sell-old-mobile-phones/used-apple-iphone-14",
  "crawl_run_id": "ObjectId('6746e000b2c3d4e5f6000010')",
  "scraped_at": "2026-11-27T03:30:12.400Z"
}
```

### Indexes
- `{ competitor_name: 1, brand: 1, model: 1, storage: 1, scraped_at: -1 }`
- `{ normalized_key: 1, scraped_at: -1 }`
- `{ crawl_run_id: 1 }`
- `{ scraped_at: -1 }`

---

## Collection 3: `crawl_runs`

Audit log and telemetry for each full or filtered crawler run.

```json
{
  "_id": "ObjectId('6746e000b2c3d4e5f6000010')",
  "competitor_name": "Cashify",
  "trigger_type": "SCHEDULED",
  "triggered_by": "apscheduler_ist_09_00",
  "job_id": null,
  "status": "COMPLETED",
  "started_at": "2026-11-27T03:30:00.000Z",
  "finished_at": "2026-11-27T04:15:42.000Z",
  "duration_seconds": 2742,
  "stats": {
    "brands_discovered": 15,
    "models_discovered": 240,
    "variants_processed": 520,
    "success_count": 480,
    "extra_question_stopped_count": 35,
    "price_not_found_count": 2,
    "skipped_blocked_count": 0,
    "failed_count": 3
  },
  "error_summary": null
}
```

### Run Status Enum
- `RUNNING`
- `COMPLETED`
- `COMPLETED_WITH_ERRORS`
- `ABORTED_BLOCKED`
- `FAILED`

### Indexes
- `{ started_at: -1 }`
- `{ competitor_name: 1, status: 1, started_at: -1 }`

---

## Collection 4: `crawl_jobs`

Job queue connecting the Express backend (`POST /api/crawler/trigger`) to the Python persistent worker.

```json
{
  "_id": "ObjectId('6746e100b2c3d4e5f6000099')",
  "competitor_name": "Cashify",
  "requested_by": "admin_dashboard",
  "options": {
    "brand": null
  },
  "status": "PENDING",
  "crawl_run_id": null,
  "created_at": "2026-11-27T06:10:00.000Z",
  "claimed_at": null,
  "completed_at": null,
  "error_message": null
}
```

### Job Status Enum
- `PENDING` — Created by backend, awaiting worker claim.
- `RUNNING` — Atomically claimed by worker via `find_one_and_update`.
- `COMPLETED` — Associated `crawl_run` finished.
- `FAILED` — Worker encountered fatal startup/runtime failure.

### Indexes
- `{ status: 1, created_at: 1 }`
- `{ created_at: -1 }`
