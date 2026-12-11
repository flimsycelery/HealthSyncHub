# HealthSync Hub

HealthSync Hub is a human-in-the-loop prototype for reconciling healthcare records from multiple sources. It detects discrepancies, proposes resolutions using configured source weights, and lets authorized reviewers accept a proposal or record a manual override. The dashboard also supports district-level workload views, follow-up tracking, source reliability analysis, and CSV intake.

**Use synthetic data for demonstrations. HealthSync Hub is not a diagnostic tool.**

## Run the deployed version

No installation is required.

1. Open the [HealthSync Hub dashboard](https://healthsynchub-1.onrender.com).
2. Sign in with an account provisioned for the deployed app. For an instructor-led demo, the administrator email is `admin@example.gov`and password is `asdfghjklasd`
3. Open **All Patients** to browse the demo records, or **Conflict Queue** to compare conflicting observations.
4. If your role permits it, accept a proposal or submit a manual override, then verify that the decision appears in **Audit Trail**.

The [FastAPI backend](https://healthsynchub.onrender.com) is separate from the dashboard. Open the dashboard link above to use the app. Deployed and local accounts are separate.

### Try New Patient Intake

1. Open the [sample intake CSV](examples/healthsync_demo_intake.csv) on GitHub and select **Download raw file**. Save it as `healthsync_demo_intake.csv`.
2. Sign in to the deployed dashboard as an administrator or clinician.
3. Open **New Patient Intake** and select the downloaded CSV.
4. Click **Upload and validate**, then review the column mapping and validation results.

The sample contains two observations for the same synthetic patient, `NP001`, from two different sources. Uploading it does **not** replace the baseline dataset, rewrite model artifacts, or add records to the existing Conflict Queue. You can return to the baseline views without restoring a backup.

### Try follow-up tracking

1. Sign in as an administrator or clinician and copy an existing synthetic patient ID from **All Patients**.
2. Open **Follow-ups** and select **Create Task**.
3. Enter the patient ID, choose a domain and an existing assignee, select a priority, and add a reason such as `Demo: verify the follow-up workflow`.
4. Set the due date to yesterday if you want to test the **Overdue** filter, then save.
5. Open the task, move it to **In progress**, add a demo note, and mark it **Completed**.
6. Check the task’s event history and confirm it also appears in the patient’s detail view.

### Try the District Map and Source Reliability

- **District Map:** Select a district or use **View queue** in the table to open its filtered Conflict Queue. The counts represent unresolved review workload, not disease incidence or clinical risk.
- **Source Reliability:** After recording a human review decision, sign in as an administrator and select **Recompute from confirmed reviews**. Compare the configured weights, learned estimates, evidence counts, and version history. A small number of reviews may still show **Insufficient evidence**.

## Run locally on Windows

**Prerequisites:** Git, Python 3.11, Node.js 24, and npm. Use PowerShell for the commands below.

### 1. Get the project and install dependencies

For a fresh checkout:
```powershell
git clone --branch feature/healthsync-extensions https://github.com/flimsycelery/HealthSyncHub.git
Set-Location HealthSyncHub
```

If you already have the project, skip cloning and open your existing checkout. From the project root, run:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip show python-multipart
npm --prefix dashboard ci
```

If `py` is unavailable, use your Python 3.11 executable to create `.venv`. If `pip show` reports that `python-multipart` is missing, make sure it is listed in `requirements.txt`, then rerun the dependency installation. FastAPI needs it to register the file upload route.

### 2. Start the API in the first PowerShell window

From the project root:
```powershell
$env:AUTH_BOOTSTRAP_EMAIL = "admin@example.gov"
$localPassword = Read-Host -Prompt "Type your local admin password" -AsSecureString
$$env:AUTH_BOOTSTRAP_PASSWORD = [System.Net.NetworkCredential]::new("",$$localPassword).Password
Remove-Variable localPassword

$env:AUTH_COOKIE_SECURE = "false"
$env:CORS_ORIGINS = "http://localhost:3000"

.\.venv\Scripts\python.exe -m uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

Type your chosen local password **when prompted**. You do not need the deployed password. Bootstrap settings may not reset a local account that already exists.

Keep this window open. Wait for `Application startup complete`, then check [http://localhost:8000/docs](http://localhost:8000/docs). The `Uvicorn running` message alone does not mean the app finished starting.

### 3. Start the dashboard in a second PowerShell window

Open a second PowerShell window, navigate to the same project root, and run:
```powershell
$env:REACT_APP_API_URL = "http://localhost:8000"
npm --prefix dashboard start
```

Open [http://localhost:3000](http://localhost:3000) and sign in with your local account. Use `localhost` consistently in browser URLs rather than switching between `localhost` and `127.0.0.1`. To stop the app, press **Ctrl+C** in each window.

### 4. Run the tests and production build

From the project root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm --prefix dashboard run build
```

If pytest is unavailable, install the project’s test dependencies in `.venv` before running the suite.

## Deploy your own copy on Render

Deploy two services from the same GitHub branch: a **Python Web Service** for FastAPI and a **Static Site** for React.

### 1. Create the backend Web Service

Connect your GitHub repository, select `feature/healthsync-extensions` (or the branch containing the project after merging), and choose the **Python** runtime.

| Render setting | Value |
| --- | --- |
| Root Directory | Leave blank |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn api.main:app --host 0.0.0.0 --port $PORT` |

On the backend service’s **Environment** page, set:

| Environment variable | Value |
| --- | --- |
| `PYTHON_VERSION` | `3.11.9` |
| `AUTH_BOOTSTRAP_EMAIL` | Your deployment administrator’s email |
| `AUTH_BOOTSTRAP_PASSWORD` | A strong, unique password stored only in Render |
| `AUTH_COOKIE_SECURE` | `true` |

Deploy the service, copy its public HTTPS URL, and check `/docs`. The Python pin matters: the project’s `numpy==1.24.3` dependency failed to build with Render’s Python 3.14 default.

### 2. Create the frontend Static Site

Connect the same repository and branch.

| Render setting | Value |
| --- | --- |
| Root Directory | `dashboard` |
| Build Command | `npm ci && npm run build` |
| Publish Directory | `build` |
| `REACT_APP_API_URL` | Your backend’s public HTTPS URL, without a trailing slash |

Deploy the site and copy its public URL. React reads `REACT_APP_API_URL` at build time, so redeploy the frontend after changing it.

### 3. Connect the frontend and backend

1. On the backend’s **Environment** page, set `CORS_ORIGINS` to the exact Static Site origin, without a trailing slash. Do not use `*` for requests that send credentials.
2. Redeploy the backend.
3. Open the Static Site URL, sign in, and verify that **All Patients** loads.
4. Test the sample CSV upload and create a synthetic follow-up task.

For the existing deployment, `REACT_APP_API_URL` is `https://healthsynchub.onrender.com`, and `CORS_ORIGINS` is `https://healthsynchub-1.onrender.com`. Substitute your own URLs when creating a separate deployment.

### 4. Preserve demo records across redeploys

Pushing the source code to GitHub does not transfer local accounts, review decisions, uploads, or follow-up tasks. Devices using the same deployed API should see the same stored records, subject to their permissions.

For records that must survive redeploys, configure persistent backend storage and point the application’s writable stores to it. If using a Render persistent disk, only files written under its mount path are preserved. Attaching a disk does not move existing records. Avoid mounting over baseline files, and verify persistence by creating a synthetic record, redeploying, and checking that it still exists.

## Features

| Module | What it does |
| --- | --- |
| Dashboard and All Patients | Show summary counts and let users browse baseline patient records. |
| Conflict Queue | Shows unresolved discrepancies and source observations. Authorized reviewers can accept a proposed resolution or record a manual override. |
| Audit Trail | Records human review decisions and provides a history of completed reviews. |
| District Map | Aggregates distinct patients with unresolved conflicts by district and links to the filtered review queue. Includes a table alternative. |
| Follow-ups | Tracks task assignment, priority, due date, status, notes, and event history. Administrators and clinicians can create tasks; community health workers can act on assigned tasks; analysts have read-only access. |
| Source Reliability | Uses confirmed human reviews to produce versioned estimates alongside configured source weights. Learned weights do not automatically change conflict proposals. |
| New Patient Intake | Uploads, validates, and maps CSVs in an isolated workspace. The limits are 5 MB and 20,000 rows. Required fields are patient ID, name, district, village, and cadre. |
| Data Quality and Analytics | Display data quality flags and aggregate summaries. |
| Administration | Manages user access and role-based permissions. |

## Architecture and tools

- **FastAPI and Uvicorn (`api/`):** Serve API routes and application services. Pydantic validates request data; `python-multipart` parses file uploads.
- **pandas:** Reads and processes tabular data, including conflict aggregation and CSV validation.
- **SQLite:** Stores selected workflow data, including follow-up tasks and reliability versions.
- **React (`dashboard/`):** Runs the dashboard. The district map renders bundled GeoJSON as SVG without external tile requests. See the [boundary data attribution](dashboard/public/geo/ATTRIBUTION.md).
- **pytest (`tests/`):** Runs the backend test suite.

**Main workflow:** Baseline records → discrepancy detection → resolution proposal → authorized human review → audit history. CSV intake and follow-up tracking are separate workflows.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| API says `Set both AUTH_BOOTSTRAP_EMAIL and AUTH_BOOTSTRAP_PASSWORD` | Set both variables in the same PowerShell window where you launch Uvicorn. Enter the password at the prompt, not in the prompt label. |
| API fails while registering the upload route | Verify that `python-multipart` is declared in `requirements.txt` and installed in the environment running the API. |
| Render fails while installing NumPy | Check the build logs for the Python version. Confirm `PYTHON_VERSION=3.11.9` is set on the backend Web Service. |
| Deployed dashboard cannot reach the API | Confirm `REACT_APP_API_URL` points to the deployed HTTPS backend, not localhost. Rebuild the frontend after changing it. Check the backend’s exact allowed origin. |
| Login succeeds, then shows **Session ended** or returns `401` | Check whether the session cookie was blocked or omitted. Local HTTP should use `SameSite=Lax` with `AUTH_COOKIE_SECURE=false`. Split-host HTTPS needs `SameSite=None; Secure`, credentialed requests, and an explicit allowed origin. Mobile browsers may still block cross-site cookies; serving both through one origin is the durable fix. Never share the cookie value. |
| Upload button is disabled or the upload fails | Sign in with an upload-authorized role, select a CSV, and check the file limits. If the request reaches the API, inspect its status and the backend logs without sharing sensitive data. |
| Previous demo decisions are missing | Confirm both devices use the same deployed API and check **Audit Trail**. Local and deployed records are separate, and ephemeral backend storage can be lost on redeploy. |

## Future scope

- Explore Kannada–English transliteration-aware record linkage.
- Serve the dashboard and API through one origin to improve browser session compatibility.
- Verify persistent storage and backup procedures before relying on the app for long-running demos.
