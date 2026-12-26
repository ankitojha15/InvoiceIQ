# InvoiceIQ

InvoiceIQ helps an accounts payable team answer a question before paying a supplier. **Does this invoice agree with what we ordered, and what needs a person to check?**

The system reads a PDF or image, extracts invoice fields with evidence, checks the arithmetic, and compares the invoice with a purchase order (PO). It explains discrepancies and records a reviewer's decision. It never transfers money or authorizes payment.

## Start here

**Current implementation at commit `4cf902a`** — a FastAPI application in `app/main.py` with `GET /health`, interactive docs at `/docs`, and dependencies in `requirements.txt`. The health response is `{"status":"healthy","service":"InvoiceIQ"}`. The API version string is metadata. The invoice workflow below is planned.

Run from the repository root on macOS or Linux using Python 3.13, the current development version. Skip environment creation if `.venv` already exists.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open [the health endpoint](http://127.0.0.1:8000/health) to verify the API. No database, OCR service or model key is required for this baseline.

**For development agents** — inspect the working tree and tests before starting. Treat this document as the product direction. Proposed routes, tables and thresholds can change as we learn. Preserve the existing health contract. Work in small, testable increments and update this document when scope changes. The developer wants to write about 70% of the code personally. Default to explaining one step, giving a small example, reviewing the implementation and suggesting a Conventional Commit. Implement directly when requested.

## Users and business outcome

- A **finance executive** enters a PO, uploads the corresponding invoice and checks extracted fields against source evidence.
- A **reviewer** investigates mismatches, corrects extraction errors and records a decision with a reason.
- An **administrator** eventually manages access, configuration and audit visibility. The first local demo simulates roles with synthetic records.

The buyer issues the PO with agreed quantities and unit prices. The supplier issues the invoice requesting payment. Version 1 uses **two-way matching** between those documents. It cannot establish whether goods arrived. Version 2 adds a goods receipt note (GRN) for three-way matching.

### Example the demo must handle

Assume INR, with no tax, fees or discounts in this example.

| Item | Ordered | Invoiced | Difference |
|---|---:|---:|---:|
| Laptop | 10 × ₹50,000 | 12 × ₹50,000 | +₹1,00,000 |
| Mouse | 20 × ₹500 | 20 × ₹550 | +₹1,000 |
| Keyboard | 15 × ₹1,000 | 15 × ₹1,000 | ₹0 |
| **Total** | **₹5,25,000** | **₹6,26,000** | **+₹1,01,000** |

The invoice adds up correctly. It still requires review because the laptop quantity and mouse unit price differ from the PO. Show both discrepancies, the expected and observed values, the source evidence and the total variance. A reviewer can distinguish a reading error from an actual billing difference.

## Version 1 scope

Start with one organization, English-language synthetic documents, INR, one invoice per upload and one PO per invoice. Assume full billing of the PO. Route partial deliveries, multiple POs, ambiguous units and unsupported currencies to review. These limits keep the first benchmark reproducible.

1. **Purchase orders** — enter a supplier, PO number, currency and item lines. Reject duplicate PO numbers within the organization.
2. **Upload** — accept PDF, JPG and PNG. Check content type, file size and page limits. Store the original privately under a generated ID and calculate a content fingerprint.
3. **Read** — extract embedded PDF text first. Use OCR for images and pages with insufficient usable text. Retain page numbers, text spans and bounding boxes when available.
4. **Structure** — map the text to a Pydantic schema. Keep missing fields empty and attach evidence to extracted values. Never invent supplier IDs, amounts or PO references.
5. **Check** — validate the fields, recompute amounts, detect duplicates and compare the invoice with the PO. Record every independent finding.
6. **Review** — show a searchable invoice list and a detail view with the original document, extracted data, PO comparison and reasons for review. Allow corrections, reruns, acceptance or rejection with a recorded reason.
7. **Audit** — retain original extraction, corrected revisions, processing attempts and decisions. Show when and why a result changes.

### Decision rules

| Condition | System behaviour |
|---|---|
| Valid fields, unambiguous lines and no discrepancies | Mark `MATCHED`. This is a comparison result only. |
| Missing evidence, unknown PO, supplier mismatch or ambiguous item | Mark `REVIEW_REQUIRED` and identify the affected fields. |
| Price, quantity, line count, currency or total differs | Show expected, observed and signed difference where comparable. Flag review. |
| Same file submitted again by the same organization | Return the existing record and avoid duplicate processing. |
| Different file with the same supplier and normalized invoice number | Flag a possible duplicate and link the prior record for review. |
| Unreadable document or unavailable provider | Record a failed attempt and a retryable reason where appropriate. Never mark it matched. |

Use Python `Decimal` and database `NUMERIC` for money. Compare quantities in the same unit. Start with exact comparisons after documented rounding to paise. Recalculate each line and the subtotal, then apply explicit taxes, fees and discounts once. Keep pre-tax comparisons separate from tax-inclusive totals. Unsupported tax or rounding cases require review.

Match items by supplier SKU first, then by an unambiguous normalized description. Do not silently pair uncertain lines or reuse the same PO line twice. Detect missing and extra lines. Use AI to interpret varied document layouts. Keep calculations, permissions and final workflow transitions deterministic.

## Architecture

Use a modular monolith with a FastAPI backend and a Streamlit client. Keep the first processing path synchronous and bounded. Introduce background workers when measured processing times or bulk uploads justify them.

```text
Streamlit review UI / API client
              |
           FastAPI
              |
    Invoice processing service
      |       |             |
      |       |             +-- PO lookup and duplicate checks
      |       +-- PDF text / OCR -> structured extraction -> validation
      +-- Private file storage                |
                                              v
                                 Reconciliation engine
                                              |
                                    Result and findings
                                              |
                             Reviewer correction or decision

PostgreSQL stores records, revisions, processing state and audit events.
```

The UI calls the API. Routes handle HTTP concerns, services implement business logic, and adapters isolate OCR, model providers and storage. The reconciliation engine accepts validated data and works without network access. Keep external calls outside long database transactions. Save each result and its audit event together.

### Proposed code layout

Create modules as features need them.

| Path | Responsibility |
|---|---|
| `app/main.py` | Application entry point and router registration |
| `app/core/` | Typed settings, logging and access policies |
| `app/api/` | HTTP routes and dependencies |
| `app/db/`, `app/models/` | Sessions, database mappings and constraints |
| `app/schemas/` | API and extraction contracts |
| `app/services/` | Validation, matching, processing and review workflows |
| `app/adapters/` | File storage, PDF, OCR and LLM integrations |
| `migrations/`, `frontend/`, `tests/` | Alembic revisions, Streamlit UI and automated tests |

### Data model

- **Supplier → purchase orders → PO lines.** Store supplier identity, PO number, date, currency, SKU, description, unit, quantity and agreed price.
- **Invoice → invoice lines.** Store original file reference and fingerprint, supplier, invoice number, invoice date, PO reference, currency, subtotal, taxes, fees, discounts and total. Lines include quantity, unit price and reported amount. Allow unresolved references until review.
- **Processing runs → extraction revisions → findings.** Record extractor and model versions, field evidence, validation results, matching method, expected and observed values, and reason codes. Keep machine output separate from human corrections.
- **Reviews and audit events.** Record actor, timestamp, affected revision, action and reason. Reprocessing creates a new revision and requires a fresh decision.

Keep processing state (`RECEIVED`, `PROCESSING`, `COMPLETED`, `FAILED`), comparison result (`MATCHED`, `REVIEW_REQUIRED`) and reviewer decision (`PENDING`, `ACCEPTED`, `REJECTED`) separate. A failed run has no successful comparison result.

### Proposed API

| Route | Purpose |
|---|---|
| `GET /health` | Existing process health check |
| `POST /purchase-orders`, `GET /purchase-orders/{id}` | Create and inspect a PO |
| `POST /invoices` | Upload a document and return the invoice ID and processing state |
| `GET /invoices`, `GET /invoices/{id}` | Filter records and inspect evidence, lines and findings |
| `POST /invoices/{id}/corrections` | Save a corrected revision and rerun checks |
| `POST /invoices/{id}/reviews` | Record a decision for a specific revision |
| `GET /invoices/{id}/events` | Retrieve authorized audit history |

## Technology and cost constraints

**Zero service charges** are a design constraint. The core demo must work locally. Never require a paid API, cloud GPU or always-on hosted database. Check package compatibility and licensing before adding dependencies.

| Area | Planned choice |
|---|---|
| API and configuration | Python, FastAPI, Uvicorn, Pydantic, pydantic-settings and python-dotenv |
| Persistence | PostgreSQL, SQLAlchemy, Alembic and private local file storage |
| Document processing | PyMuPDF for native PDF text, PaddleOCR for scans, optional OpenCV preprocessing |
| Extraction | Deterministic baseline, optional local model through Ollama or Groq free tier for synthetic data |
| UI and quality | Streamlit, pytest, HTTPX, Docker Compose and GitHub Actions within free allowances |

Treat document content as untrusted data. An extraction model returns candidate fields only and has no authority to execute actions. Validate model output, apply timeouts and fall back to manual review when quotas run out. Use synthetic fixtures in the repository. Keep credentials in local environment variables, publish placeholders only, and exclude raw uploads and sensitive text from logs. Require authentication, role checks and record-level access controls before any shared deployment.

## Build order and acceptance tests

1. **Foundation** — add typed settings and a health endpoint test. Keep startup independent of optional AI providers.
2. **First working comparison** — define PO and invoice schemas, then implement a pure Python comparison using the example above. Test exact matches, quantity and price differences, rounding and missing lines before connecting OCR.
3. **Persistence** — add migrations, purchase order APIs, invoice storage and duplicate handling. Test restarts and repeated submissions.
4. **Extraction** — ingest native PDFs, then scans. Compare rules against model-assisted extraction on the same labeled documents. Surface missing evidence.
5. **Review** — connect the Streamlit dashboard, corrections and audit trail. Verify that a stale review cannot overwrite a newer revision.
6. **Release** — run integration and regression tests in CI, document local startup and publish a reproducible demo with synthetic samples.

**MVP completion test** — a reviewer can enter a PO, upload a matching PDF and see `MATCHED`, upload the example mismatch as a scan and see both findings, retry the same upload without a second record, correct an OCR error, and inspect the complete decision history after restarting the app.

### Evaluation

Keep labeled synthetic examples across multiple supplier layouts, including rotated scans, missing fields and near-duplicates. Reserve unseen layouts for final evaluation. Report sample counts and separate native PDFs from scans.

- Measure normalized field accuracy, line-item precision and recall, duplicate detection precision and recall, and discrepancy recall.
- Count incorrect automatic matches separately. Require zero false matches on the critical regression cases before release.
- Record manual review rate, correction rate, provider failures and median and p95 processing time per document.
- Track dataset, code, prompt and model versions with every report. Publish only measured results and explain failures.

## Future roadmap

| Stage | Scope and reason |
|---|---|
| V2 — purchasing workflows | Add GRNs, partial deliveries, multiple invoices per PO and three-way matching to detect billing beyond received quantities. |
| V2 — model development | Collect reviewed corrections, benchmark a scikit-learn classifier and anomaly detector, then evaluate PyTorch and a layout-aware model such as LayoutLMv3 if labeled data supports it. Track experiments in MLflow. |
| V2 — operations | Add bulk ingestion, Celery and Redis workers, bounded retries, job status, Prometheus and Grafana when load justifies them. |
| Later — assisted investigation | Consider LangGraph for read-only evidence gathering and discrepancy explanations. Keep reviewer decisions explicit and traceable. |
| Later — organizational use | Add multi-tenant isolation, configurable approval policies, export integrations, retention controls and tested backup recovery. |

Prioritize reliable matching and inspectable evidence over additional frameworks. The flagship demo should make it easy to explain what the model reads, what Python verifies, what the reviewer decides and how each result is measured.
