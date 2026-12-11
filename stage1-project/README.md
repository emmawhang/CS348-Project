# Coffee Shop Orders — CS348 Stage 2

A React interface and Flask/SQLite API for inserting, updating, and deleting orders and displaying filtered reports.

## Deploy to Google Cloud

See [Compute Engine deployment](DEPLOYMENT.md) for VM setup, the deployment script, and verification.

## Run locally

From `stage1-project`, create a Python environment and start the API:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python backend/app.py
```

In another terminal, from `stage1-project/frontend`:

```sh
npm ci
npm run dev
```

Open the URL printed by Vite. Vite proxies `/api` to Flask at `http://127.0.0.1:5000`. The backend creates and seeds `backend/coffee_shop.db` on startup. The DB persists orders between restarts; it is excluded from Git. Startup adds lookup tables to existing databases without deleting orders. Use `COFFEE_SHOP_DATABASE=/absolute/path/demo.db` when starting the backend to use a separate database.

## Stage 2 deliverables

- The database design and Stage 2 demo walkthrough are kept in the local `docs/` directory.
- CRUD: the order form plus Edit/Delete buttons; Flask POST/PUT/DELETE `/api/orders`.
- Reporting: customer, category, status, inclusive date and total ranges; SQL-backed results refresh after changes. Dates are UTC.
- Dynamic UI: all selectable choices come from `/api/options`; **Refresh data** reloads options and results after external database changes.

The original Stage 1 requirements are not in this repository. Confirm that these order-management and reporting features match the approved scope. Present or record the 5–15 minute demo; documentation alone does not complete that deliverable.

## Verification

With the Python environment active, from `stage1-project`:

```sh
python -m unittest discover -s tests -v
```

Tests use a temporary SQLite database and cover CRUD, report changes, combined filters/ranges, invalid input, cascade deletion, and database-driven options. From `frontend`, run `npm run build` and `npm run lint`.

## Stage 3

- The order API binds request values and uses an explicit allowlist for drink and food SQL identifiers.
- Order creation and update use short `BEGIN IMMEDIATE` transactions. The update checks for the order while holding the write transaction. Delete uses the existing foreign-key cascade.
- Initialization adds indexes on `OrderItem(order_id)` and `"Order"(customer_id)`. The report's customer-filter join and the cascading delete have query-plan regression tests.
- [Compute Engine deployment](DEPLOYMENT.md) covers the database initializer, Gunicorn, and same-origin API routing.

The unittest suite also covers SQL punctuation in inputs, rollback on line-item failures, committed visibility under writer contention, and foreign-key integrity. Use the project virtual environment to run it.

## AI Usage

I used OpenAI Codex to audit the React, Flask, and SQLite project and implement Stage 3 changes. Codex reviewed parameterized SQL, inspected schema and indexes, implemented the identifier allowlist and transaction handling, separated WSGI import from initialization, and drafted the Compute Engine and Azure VM instructions using official documentation.

Codex evaluated candidate indexes with SQLite `EXPLAIN QUERY PLAN` on an in-memory copy of the local database. All 10 unittest cases passed against an isolated temporary database. The frontend build and lint passed. Fresh initialization through the Flask CLI and migration of a legacy test fixture also passed.

- Other AI tools or earlier assistance: [Add tool names and describe how they were used.]
- Student review and submission verification: [Add reviewer, final test commands and results.]
- Compute Engine deployment verification: [Add VM smoke-test results when completed.]
