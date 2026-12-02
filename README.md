# Sellit Competitor Price Tracker

Automated competitor price intelligence platform for **Sellit** (`https://sellit.co.in/`), starting with **Cashify** (`https://www.cashify.in/`).

## Documentation

- [System Architecture & Deployment Plan](docs/architecture.md)
- [MongoDB Atlas Database Design](docs/mongodb-schema.md)
- [REST API Contracts & Endpoints](docs/api-contracts.md)

## Folder Structure

```text
sellit-price-tracker/
├── frontend/                  # React + Vite + Tailwind CSS (Vercel)
│   ├── .env.example
│   └── src/
│       ├── components/
│       ├── pages/
│       ├── layouts/
│       ├── services/
│       ├── hooks/
│       └── utils/
├── backend/                   # Node.js + Express + ExcelJS (Render Web Service)
│   ├── .env.example
│   └── src/
│       ├── models/
│       ├── routes/
│       ├── controllers/
│       ├── middleware/
│       ├── services/
│       └── config/
├── crawler/                   # Python + Playwright + APScheduler (Render Worker)
│   ├── .env.example
│   ├── browser/
│   ├── navigation/
│   ├── discovery/
│   ├── extraction/
│   ├── validation/
│   ├── database/
│   ├── scheduling/
│   ├── competitors/
│   ├── logging/
│   └── tests/
├── docs/
│   ├── architecture.md
│   ├── api-contracts.md
│   └── mongodb-schema.md
├── .gitignore
└── README.md
```
