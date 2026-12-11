# OmniResearchEngine
Engine to automatize the creation of Financial Reports

## Security configuration (backend.py)
- `OMNI_CORS_ORIGINS`: comma-separated allowed origins for `/api/*` (default `http://localhost:8501,http://127.0.0.1:8501`; `*` is ignored).
- `OMNI_CRM_PUSH_TOKEN`: required to enable `POST /api/crm/push`; send it as `Authorization: Bearer <token>` or `X-Omni-Token`.
- `OMNI_CRM_WEBHOOK` / `OMNI_CRM_API_KEY`: CRM webhook and its API key, kept server-side only (never in the browser).

Tests: `.venv/bin/python -m unittest discover -s tests -v`
