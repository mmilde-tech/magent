---
name: rest-api-backend
description: Build or change a small HTTP/REST API (Python FastAPI/Flask or Node Express) and test it with real requests.
triggers: rest api, api endpoint, endpoint, backend, fastapi, flask, express server, http server, web server, json api, crud
version: 1.0.0
---

# rest-api-backend

## Choose
Follow the framework already in the project. New project: Python → FastAPI (+ `uvicorn`); Node → Express.
Install into the project only (venv / `npm install` in the folder).

## Rules
- Routes are nouns with HTTP verbs: `GET /items`, `GET /items/{id}`, `POST /items`, `PATCH /items/{id}`,
  `DELETE /items/{id}`. Return JSON with correct status codes: 200/201/204, 400 bad input, 404 missing,
  409 conflict, 500 only for real bugs.
- Validate input at the edge (FastAPI/Pydantic models; in Express check `req.body` fields) and return a
  JSON error `{ "error": "..." }` with the reason.
- Config from environment variables with safe defaults (`PORT`, `DATABASE_URL`); never commit secrets —
  add `.env.example`, keep `.env` in `.gitignore`.
- Storage: start with SQLite or an in-memory dict when the user did not name a database (see
  **sql-database**). Parameterised queries only.
- Bind to `127.0.0.1` by default. CORS only for the origins the frontend uses.

## Test with real requests
1. Start the server with `run_terminal` and `background=true` (e.g. `uvicorn app.main:app --port 8000`,
   `node server.js`). Read its log with `background_process` `read` until it says it is listening.
2. Call every route you changed: `curl -s -i http://127.0.0.1:8000/items` (PowerShell: `curl.exe`), including
   one bad request. Quote status lines and bodies.
3. Stop it with `background_process` `stop` unless the user wants it running. Add a test file for the routes
   when the project has tests (FastAPI `TestClient`, `supertest`).
