# BookMyCut

Every free barber slot in a Ukrainian city on one page, whichever booking platform
each barbershop uses (Altegio, Booksy, Easyweek). BookMyCut merges their free times and
books the chosen slot back into the shop's own platform. The platform adapters are
**mocks with fictional shops**, because real access needs partner agreements (see the
[product definition](docs/product-definition.md)).

Built as the final project of **SDT 316 (DevOps)**. The point of the project is the
infrastructure under a deliberately tiny app.

- Product definition: [docs/product-definition.md](docs/product-definition.md)
- Architecture: [docs/architecture.md](docs/architecture.md)
- Runbook (deploy, rollback, troubleshooting): [docs/runbook.md](docs/runbook.md)
- Write-up with all evidence: [docs/write-up.md](docs/write-up.md)

**Track: local.** A 3-node minikube cluster on one machine, Terraform for everything
inside it, images built by GitHub Actions and pulled from GHCR.

## What's in the repo

| Path | What |
|---|---|
| `app/` | FastAPI service, mock platform adapters (`providers.py`), the single HTML page |
| `tests/` | pytest suite, runs against a real PostgreSQL |
| `Dockerfile`, `.dockerignore` | Multi-stage, non-root, 103 MB Alpine image |
| `docker-compose.yml` | App + PostgreSQL locally with one command |
| `.github/workflows/ci.yml` | Lint → test → build, push to GHCR on `main` |
| `terraform/` | Namespace, DB Secret (generated password), PostgreSQL StatefulSet, node label |
| `k8s/` | App ConfigMap, Deployment (3 replicas), Service, PodDisruptionBudget |
| `scripts/` | Cluster creation and the failover demonstration |

## API

| Method | Path | |
|---|---|---|
| GET | `/api/search?city=Kyiv&date=2026-12-10&after=18:00` | Free slots across every shop in the city, earliest first |
| POST | `/api/bookings` | Book `{shop_id, barber, starts_at, customer_name, customer_phone}` → 201 with the platform reference, or 409 if taken |
| DELETE | `/api/bookings/{id}` | Cancel → 204 |
| GET | `/api/cities`, `/api/shops?city=` | Catalogue |
| GET | `/api/slots?shop=&barber=&date=` | One barber's day at one shop |
| GET | `/api/bookings?date=…` | Operator view of bookings made through BookMyCut |
| GET | `/healthz` | Liveness (process only) |
| GET | `/readyz` | Readiness (checks the database) |
| GET | `/` | Booking page |

Every response carries an `X-Served-By` header with the pod name.

## Run it from a clean machine

### Prerequisites

Docker Desktop, plus for the cluster: minikube, kubectl and Terraform ≥ 1.6.
Python 3.12 only if you want to run the tests outside Docker.

```powershell
winget install Docker.DockerDesktop Kubernetes.minikube Kubernetes.kubectl Hashicorp.Terraform Python.Python.3.12
```

### 1. Just the app (Docker Compose)

```powershell
git clone https://github.com/ssolyin/bookmycut.git
cd bookmycut
Copy-Item .env.example .env     # then set DB_PASSWORD in .env
docker compose up --build
```

Open http://localhost:8000.

### 2. Tests

```powershell
docker compose up -d db
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
$env:DB_PASSWORD = "<the password from .env>"
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\ruff check .
```

### 3. The Kubernetes deployment

```powershell
# a) 3-node cluster (≈ 3 min, needs ~6 GB RAM for Docker)
.\scripts\cluster-up.ps1

# b) Namespace, Secret and PostgreSQL via Terraform
terraform -chdir=terraform init
terraform -chdir=terraform apply

# c) The app (image from GHCR, tag pinned in k8s/kustomization.yaml)
kubectl apply -k k8s
kubectl -n bookmycut rollout status deployment/bookmycut

# d) Open the booking page (keeps a tunnel open in that terminal)
minikube service bookmycut -n bookmycut -p bookmycut
```

### 4. Failover demonstration

```powershell
.\scripts\failover-demo.ps1                  # drains a node running a replica
.\scripts\failover-demo.ps1 -Mode stop       # hard-stops a node instead
.\scripts\failover-demo.ps1 -Restore         # ...and puts the node back afterwards
```

### 5. Teardown

```powershell
.\scripts\teardown.ps1                 # app, Terraform resources, leftover volume data
.\scripts\teardown.ps1 -DeleteCluster  # ...and the minikube cluster too
```

`terraform destroy` alone is not enough on minikube: the storage provisioner keeps the
PostgreSQL files on the node and reuses them for the next volume, so a re-apply would
start the database with the old password. The script cleans that up too.

### 6. Rolling update and rollback under traffic

```powershell
.\scripts\rollout-demo.ps1 -Action apply   # deploy the sha pinned in k8s/kustomization.yaml
.\scripts\rollout-demo.ps1 -Action undo    # kubectl rollout undo
```

## Configuration

All configuration is environment variables (ConfigMap / Secret in Kubernetes, `.env`
in Compose): `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`,
`ENABLED_PROVIDERS` (comma-separated adapters), `MOCK_BUSY_PERCENT` (share of slots the
mocks report as taken), `SEARCH_LIMIT`, `LOG_LEVEL`, `TZ`.
