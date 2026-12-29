# FoodShare – Food Donation & Redistribution Platform with DevOps

FoodShare is a full-stack, mobile-responsive web platform designed to reduce food waste by connecting **Food Givers** (restaurants, hotels, marriage halls, hostels, caterers, event organisers) with **Food Receivers** (NGOs, shelters, and individuals) — backed by a practical DevOps stack (**Docker, Docker Compose, PostgreSQL, Prometheus, Grafana, Pytest, GitHub Actions CI/CD, and AWS EC2**).

---

## 1. Key Features

- **Role-Based Authentication:** Secure sign-up and login using Werkzeug password hashing (`scrypt` / `pbkdf2`) and HTTP-only Flask sessions.
- **Food Giver Dashboard:** Post surplus food with photos, category, veg/non-veg tag, meal count, cooking timestamp, pickup deadline, free or low-price option, private pickup contact info, and a mandatory **food safety confirmation**.
- **Food Receiver Dashboard:** Search by name and filter by location, category, veg/non-veg, minimum meals, and free/low-price status.
- **Privacy Before Claim:** Private phone numbers, emails, and exact pickup instructions stay hidden until a receiver successfully claims the listing.
- **Single-Claim Atomic Locking:** Database transactions (`UPDATE ... WHERE status = 'available'` + `UNIQUE` foreign key on `food_claims.listing_id`) prevent two receivers from claiming the same listing at the same time.
- **Automatic Expiry:** Listings past their pickup deadline automatically expire, disappear from the available feed, and cannot be claimed.
- **Analytics Dashboard:** Live totals for meals donated, meals claimed, total listings, active donations, expired listings, category breakdowns, and completed pickup history.
- **DevOps Monitoring:** Built-in `/health` check and `/metrics` endpoint scraped by Prometheus and visualized in Grafana.

---

## 2. How Frontend, Backend, and Database Communicate

```text
+-----------------------+      HTTP / JSON / FormData      +------------------------+
|   Browser Frontend    | <------------------------------> |  Flask REST API (Web)  |
| HTML5 + CSS3 + JS     |   fetch('/api/listings', ...)    |  Gunicorn + SQLAlchemy |
+-----------------------+                                  +-----------+------------+
                                                                       |
                                                              SQL Queries / Transactions
                                                                       v
+-----------------------+      Scrape /metrics (15s)       +------------------------+
|      Prometheus       | -------------------------------> |     PostgreSQL DB      |
+-----------+-----------+                                  | (or SQLite locally)    |
            |                                              +------------------------+
            v PromQL Queries
+-----------------------+
|   Grafana Dashboard   |
|  http://localhost:3000|
+-----------------------+
```

1. **Frontend (`app/templates/` + `app/static/js/`):** Renders clean responsive HTML pages. Vanilla JavaScript uses `fetch()` to call REST API endpoints (such as `POST /api/listings` or `POST /api/listings/1/claim`) and dynamically updates cards, modals, and charts without full page reloads.
2. **Backend (`app/routes.py` + `app/models.py`):** Flask validates inputs, checks the user's session cookie and role (`giver` vs `receiver`), validates uploaded photos with Pillow, records Prometheus request metrics, and executes SQLAlchemy queries.
3. **Database (`PostgreSQL` in Docker / `SQLite` fallback locally):** Stores `users`, `food_listings`, `food_claims`, and `donation_history`. When a receiver clicks **Claim**, Flask runs an atomic conditional `UPDATE` inside a database transaction so only one concurrent request succeeds.

---

## 3. Project Folder Structure & File Explanations

```text
foodshare/
├── app/
│   ├── __init__.py                 # Flask app factory, error handlers, DB table initialization
│   ├── config.py                   # Loads .env variables, DB URI, upload limits & test config
│   ├── models.py                   # SQLAlchemy tables: User, FoodListing, FoodClaim, DonationHistory
│   ├── metrics.py                  # Prometheus counters, gauges, latency histograms & /metrics route
│   ├── routes.py                   # Web pages, Auth API, Listings API, Claim transactions, Analytics
│   ├── templates/                  # Jinja2 HTML5 pages (landing, auth, dashboards, analytics)
│   └── static/
│       ├── css/styles.css          # Mobile-responsive green & white sustainability theme
│       ├── js/                     # Vanilla JS controllers (app.js, landing.js, auth.js, giver.js, receiver.js, analytics.js)
│       ├── img/default-food.svg    # Fallback illustration when no food photo is uploaded
│       └── uploads/                # Securely stored uploaded food photos (ignored by Git)
├── tests/                          # Automated Pytest suite (auth, RBAC, uploads, claims, expiry, metrics)
├── prometheus/
│   └── prometheus.yml              # Tells Prometheus to scrape Flask /metrics every 15 seconds
├── grafana/
│   ├── provisioning/               # Auto-connects Prometheus datasource and loads FoodShare dashboard
│   └── dashboards/
│       └── foodshare-dashboard.json# Pre-built Grafana panels for availability, traffic, errors & latency
├── .github/workflows/
│   └── ci-cd.yml                   # GitHub Actions: Pytest -> Docker build & smoke test -> EC2 deploy
├── Dockerfile                      # Multi-stage Python 3.12 + Gunicorn container image
├── docker-compose.yml              # Runs Flask, PostgreSQL, Prometheus, and Grafana together
├── requirements.txt                # Pinned Python dependency ranges
├── run.py                          # Application entry point for local dev and Gunicorn
├── .env.example                    # Template environment variables (safe to commit)
├── .gitignore                      # Keeps .env, .venv, DB files, and user uploads out of Git
├── DEPLOY_AWS.md                   # Complete Ubuntu AWS EC2 deployment & HTTPS setup guide
└── README.md                       # Project handbook and macOS setup instructions
```

---

## 4. Local Setup on macOS (Beginner-Friendly)

> **Why every command is used:**
> - `python3 -m venv .venv`: Creates an isolated Python environment so project libraries do not conflict with macOS system Python.
> - `source .venv/bin/activate`: Activates that virtual environment in your terminal session.
> - `pip install -r requirements.txt`: Installs Flask, SQLAlchemy, Pytest, Gunicorn, Pillow, and Prometheus client.
> - `cp .env.example .env`: Creates your private local environment settings file from the template.

### Step 1: Open the project directory
```bash
cd /Users/archana/Desktop/Deveops
```

### Step 2: Create and activate a Python virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Step 3: Install dependencies
```bash
pip install -r requirements.txt
```

### Step 4: Configure local environment variables
```bash
cp .env.example .env
```
If you do **not** have PostgreSQL installed locally on macOS yet, open `.env` and comment out `DATABASE_URL=...` (starting with `#`). FoodShare will automatically create a local SQLite database at `instance/foodshare.db` for quick testing!

*(Optional)* If you want local PostgreSQL via Homebrew on macOS:
```bash
brew install postgresql@16
brew services start postgresql@16
createdb foodshare_db
```
Then set `DATABASE_URL=postgresql://localhost:5432/foodshare_db` in `.env`.

### Step 5: Run automated tests first
```bash
pytest -v
```

### Step 6: Start the Flask app locally
```bash
FLASK_ENV=development python3 run.py
```
Open your browser at **http://127.0.0.1:5001** (FoodShare defaults to port `5001` locally so it does not clash with macOS AirPlay Receiver on port `5000`).

---

## 5. Running the Full DevOps Stack with Docker Compose

Docker runs **4 connected containers** automatically:
1. `db` (`postgres:16-alpine`) — PostgreSQL database with healthcheck and persistent volume.
2. `web` (built from `Dockerfile`) — Python 3.12 + Gunicorn serving Flask on port `5000`.
3. `prometheus` (`prom/prometheus`) — Collects metrics from `http://web:5000/metrics` on port `9090`.
4. `grafana` (`grafana/grafana`) — Pre-configured dashboard visualizing FoodShare metrics on port `3000`.

### Install Docker Desktop on macOS
Download and open **Docker Desktop for Mac** from [docker.com](https://www.docker.com/products/docker-desktop/), or via Homebrew:
```bash
brew install --cask docker
```

### Start all services
```bash
# Make sure .env exists (docker-compose reads Postgres & Grafana passwords from it)
cp -n .env.example .env

# Build the Flask image and start all 4 containers in the background
docker compose up -d --build
```

### Useful Docker Compose commands (explained)
| Command | What it does |
|---|---|
| `docker compose ps` | Shows running status and health of all 4 containers |
| `docker compose logs -f web` | Streams live Flask/Gunicorn logs |
| `docker compose exec db psql -U foodshare -d foodshare_db` | Opens an interactive SQL prompt inside PostgreSQL |
| `docker compose down` | Stops and removes containers (keeps database volume data safe) |
| `docker compose down -v` | Stops containers AND deletes database volumes (fresh reset) |

### Service URLs in Docker Compose
- **FoodShare App:** http://localhost:5000
- **Health Endpoint:** http://localhost:5000/health
- **Raw Prometheus Metrics:** http://localhost:5000/metrics
- **Prometheus UI:** http://localhost:9090
- **Grafana Dashboard:** http://localhost:3000 (Default login: `admin` / `foodshare_grafana_pass`)

---

## 6. How the CI/CD Pipeline Works (GitHub Actions)

The workflow in [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml) automates quality checks and deployment whenever code is pushed to `main`:

1. **Test Job:** Spins up an Ubuntu runner with Python 3.12, installs `requirements.txt`, and executes `pytest -v`. If any test fails, deployment stops immediately.
2. **Build & Smoke-Test Job:** Builds the production multi-stage `Dockerfile`, boots the container briefly, verifies `GET /health` returns HTTP `200`, and confirms `/metrics` exports Prometheus counters.
3. **Deploy Job (`main` branch only):** Authenticates AWS credentials from GitHub Secrets, connects via SSH to your Ubuntu EC2 server, runs `git pull origin main`, and runs `docker compose up -d --build --remove-orphans` for zero-hassle updates.

Full instructions for EC2 setup, Security Groups, HTTPS (Nginx + Certbot), and GitHub Secrets are in [DEPLOY_AWS.md](DEPLOY_AWS.md).

---

## 7. Common Errors & Solutions

| Error | Cause | Solution |
|---|---|---|
| `Address already in use` on port `5000` (macOS) | macOS **AirPlay Receiver** listens on port `5000` by default | Use `python3 run.py` (which uses port `5001` locally), or turn off AirPlay Receiver in *System Settings -> General -> AirDrop & Handoff*. In `docker-compose.yml`, change `"5000:5000"` to `"5001:5000"` if needed. |
| `could not connect to server: Connection refused` (PostgreSQL) | Running locally with `DATABASE_URL` pointing to `db:5432` (which only exists inside Docker) | For local non-Docker runs, comment out `DATABASE_URL` in `.env` so SQLite is used, or run `docker compose up -d --build`. |
| `Cannot connect to the Docker daemon` | Docker Desktop is not running | Open the **Docker** application on macOS and wait until the whale icon shows running. |
| `Safety confirmation required` (`400`) | Checkbox was not ticked before submitting food | Tick the food safety confirmation box in the Giver Dashboard (`safety_confirmed=true`). |
| `413 Request Entity Too Large` | Uploaded photo exceeds `MAX_UPLOAD_MB` (`5 MB` default) | Upload a smaller image (PNG/JPG/WEBP/GIF under 5 MB). |
| `Permission denied (publickey)` when SSHing to EC2 | Wrong file permissions on `.pem` key or wrong EC2 username | Run `chmod 400 your-key.pem` and use `ubuntu@<EC2_IP>` for Ubuntu AMIs. |

---

## 8. Interview Explanation Cheat Sheet

- **Why multi-stage Dockerfile?** Separates dependency installation (`builder`) from the clean runtime image (`runtime`), reducing image size and running as a non-root user (`foodshare`) for security.
- **How do you prevent double-booking / race conditions when claiming food?** Using an atomic conditional SQL `UPDATE` (`WHERE status = 'available' AND pickup_deadline > now`) combined with a database `UNIQUE` constraint on `food_claims.listing_id`.
- **How do Prometheus and Grafana work together?** Flask exposes metrics at `/metrics` using `prometheus_client` (pull model). Prometheus scrapes `/metrics` every 15 seconds and stores time-series data. Grafana queries Prometheus using PromQL to plot availability, RPS, error rates, and p95 latency.
