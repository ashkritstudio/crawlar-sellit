# Sellit Competitor Price Tracker — API Contracts & Endpoint Proposal

Base URL (local): `http://localhost:5000/api`  
Base URL (production): `https://<render-backend-service>.onrender.com/api`

## Conventions

- **Content-Type:** `application/json` (except file downloads `.xlsx` / `.csv`).
- **Protected Routes:** Admin mutation endpoints (manual crawler trigger) require header `X-Admin-Key: <ADMIN_API_KEY>`.
- **Standard Error Envelope:**

```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Invalid query parameter: limit must be between 1 and 200.",
    "request_id": "req_9f2a1c"
  }
}
```

---

## 1. Health & System Status

### `GET /api/health`
Verifies Express API uptime and MongoDB Atlas connectivity.

- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "status": "healthy",
    "database": "connected",
    "timestamp": "2026-11-27T08:15:00.000Z"
  }
}
```

---

## 2. Dashboard Summary & KPIs

### `GET /api/dashboard/summary`
Returns high-level metrics for the Admin Dashboard header cards and latest crawl telemetry.

- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "total_tracked_variants": 520,
    "total_brands": 15,
    "status_breakdown": {
      "SUCCESS": 480,
      "EXTRA_QUESTION_STOPPED": 35,
      "PRICE_NOT_FOUND": 2,
      "SKIPPED_BLOCKED": 0,
      "FAILED": 3
    },
    "latest_crawl_run": {
      "id": "6746e000b2c3d4e5f6000010",
      "competitor_name": "Cashify",
      "trigger_type": "SCHEDULED",
      "status": "COMPLETED",
      "started_at": "2026-11-27T03:30:00.000Z",
      "finished_at": "2026-11-27T04:15:42.000Z"
    },
    "active_job": null
  }
}
```

---

## 3. Prices & Comparisons

### `GET /api/prices`
Paginated, filterable list of latest observed prices (`latest_prices`). Supports searching and brand/competitor/status filtering.

- **Query Parameters:**
  - `competitor` (optional, e.g. `Cashify`)
  - `brand` (optional, e.g. `Apple`)
  - `search` (optional, substring match on `model` or `brand`)
  - `status` (optional: `SUCCESS`, `EXTRA_QUESTION_STOPPED`, `PRICE_NOT_FOUND`, `SKIPPED_BLOCKED`, `FAILED`)
  - `sortBy` (optional: `scraped_at`, `up_to_price`, `brand`, `model`; default `scraped_at`)
  - `sortOrder` (optional: `asc` | `desc`; default `desc`)
  - `page` (default `1`)
  - `limit` (default `25`, max `200`)

- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "items": [
      {
        "id": "6746e0a1b2c3d4e5f6000001",
        "competitor_name": "Cashify",
        "brand": "Apple",
        "model": "iPhone 14",
        "storage": "128 GB",
        "up_to_price": 32500,
        "raw_price_text": "₹32,500",
        "currency": "INR",
        "status": "SUCCESS",
        "status_reason": null,
        "source_url": "https://www.cashify.in/sell-old-mobile-phones/used-apple-iphone-14",
        "scraped_at": "2026-11-27T03:30:12.400Z"
      }
    ],
    "pagination": {
      "page": 1,
      "limit": 25,
      "total": 520,
      "total_pages": 21
    }
  }
}
```

### `GET /api/prices/filters`
Returns distinct brands, competitors, and statuses for populating dashboard filter dropdowns.

- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "competitors": ["Cashify"],
    "brands": ["Apple", "OnePlus", "Samsung", "Xiaomi"],
    "statuses": ["SUCCESS", "EXTRA_QUESTION_STOPPED", "PRICE_NOT_FOUND", "SKIPPED_BLOCKED", "FAILED"]
  }
}
```

### `GET /api/prices/compare`
Compares Sellit reference prices (when configured/ingested) against Cashify and any future competitors, grouped by `(brand, model, storage)`.

- **Query Parameters:** `brand`, `search`, `page`, `limit`
- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "items": [
      {
        "normalized_key": "apple|iphone 14|128gb",
        "brand": "Apple",
        "model": "iPhone 14",
        "storage": "128 GB",
        "sellit_price": 33000,
        "competitors": {
          "Cashify": {
            "up_to_price": 32500,
            "diff_amount": 500,
            "diff_percent": 1.54,
            "status": "SUCCESS",
            "source_url": "https://www.cashify.in/...",
            "scraped_at": "2026-11-27T03:30:12.400Z"
          }
        }
      }
    ],
    "pagination": { "page": 1, "limit": 25, "total": 120, "total_pages": 5 }
  }
}
```

---

## 4. Price History

### `GET /api/history`
Returns time-series observations from `price_history` for a specific device variant (used for price trend charts).

- **Query Parameters:**
  - `brand` (required)
  - `model` (required)
  - `storage` (required)
  - `competitor` (optional, e.g. `Cashify`)
  - `days` (optional integer, default `30`, max `365`)

- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "brand": "Apple",
    "model": "iPhone 14",
    "storage": "128 GB",
    "points": [
      {
        "competitor_name": "Cashify",
        "up_to_price": 33000,
        "status": "SUCCESS",
        "scraped_at": "2026-11-20T03:30:00.000Z"
      },
      {
        "competitor_name": "Cashify",
        "up_to_price": 32500,
        "status": "SUCCESS",
        "scraped_at": "2026-11-27T03:30:12.400Z"
      }
    ]
  }
}
```

---

## 5. Exports (Excel & CSV)

### `GET /api/exports/excel`
Streams a formatted `.xlsx` workbook generated via **ExcelJS** containing the filtered latest prices (`competitor`, `brand`, `model`, `storage`, `status`, `search`).

- **Response `200 OK`:**
  - `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
  - `Content-Disposition: attachment; filename="sellit-competitor-prices-2026-11-27.xlsx"`

### `GET /api/exports/csv`
Streams a UTF-8 `.csv` export matching the same query filters.

- **Response `200 OK`:**
  - `Content-Type: text/csv; charset=utf-8`
  - `Content-Disposition: attachment; filename="sellit-competitor-prices-2026-11-27.csv"`

---

## 6. Crawler Control & Execution History

### `POST /api/crawler/trigger` *(Protected: `X-Admin-Key`)*
Queues a manual crawl job in `crawl_jobs` if no job is currently `PENDING` or `RUNNING`.

- **Request Body:**
```json
{
  "competitor_name": "Cashify",
  "brand": null
}
```

- **Response `202 Accepted`:**
```json
{
  "success": true,
  "data": {
    "job_id": "6746e100b2c3d4e5f6000099",
    "status": "PENDING",
    "competitor_name": "Cashify",
    "created_at": "2026-11-27T08:20:00.000Z"
  }
}
```
- **Response `409 Conflict`** if a crawl job is already `PENDING` or `RUNNING`.

### `GET /api/crawler/runs`
Lists recent scheduled and manual crawl runs from `crawl_runs`.

- **Query Parameters:** `page` (default `1`), `limit` (default `20`)
- **Response `200 OK`:**
```json
{
  "success": true,
  "data": {
    "items": [
      {
        "id": "6746e000b2c3d4e5f6000010",
        "competitor_name": "Cashify",
        "trigger_type": "SCHEDULED",
        "status": "COMPLETED",
        "started_at": "2026-11-27T03:30:00.000Z",
        "finished_at": "2026-11-27T04:15:42.000Z",
        "stats": {
          "brands_discovered": 15,
          "models_discovered": 240,
          "variants_processed": 520,
          "success_count": 480,
          "extra_question_stopped_count": 35,
          "price_not_found_count": 2,
          "skipped_blocked_count": 0,
          "failed_count": 3
        }
      }
    ],
    "pagination": { "page": 1, "limit": 20, "total": 14, "total_pages": 1 }
  }
}
```

### `GET /api/crawler/jobs/:jobId`
Polls the status of a manually triggered crawl job (`PENDING` → `RUNNING` → `COMPLETED` / `FAILED`).
