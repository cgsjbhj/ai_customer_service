## ADDED Requirements

### Requirement: Container Images

The system SHALL provide two Dockerfiles:

- **Dockerfile.backend**: Multi-stage Python 3.12-slim image with uv package manager, containing all application code (app/, consumer/, scheduler/, utils/, proto/, alembic/) and dependencies. The image SHALL support three run modes via different container commands: `uvicorn app.main:app --host 0.0.0.0 --port 8000` (api), `python -m scheduler.main` (scheduler), and `python -m consumer.main` (consumer).
- **Dockerfile.frontend**: Multi-stage build with Node.js v22 stage for `yarn build` and Nginx alpine stage for serving static files. The Nginx config SHALL reverse-proxy `/api/*` and `/ws/*` to the backend Service.

#### Scenario: Backend image supports api mode

- **WHEN** container starts with command `uvicorn app.main:app --host 0.0.0.0 --port 8000`
- **THEN** a FastAPI server listens on port 8000 and responds to `/health`

#### Scenario: Backend image supports scheduler mode

- **WHEN** container starts with command `python -m scheduler.main`
- **THEN** the Asyncz scheduler starts with registered cron tasks

#### Scenario: Backend image supports consumer mode

- **WHEN** container starts with command `python -m consumer.main`
- **THEN** the FastStream consumer connects to Redis and begins consuming from the task stream

#### Scenario: Frontend image serves static files

- **WHEN** container starts
- **THEN** Nginx serves the Vue SPA on port 80 and proxies `/api/*` requests to backend service

### Requirement: Middleware Deployments

The system SHALL provide three independent Kubernetes Deployments for middleware services, each with its own PersistentVolumeClaim and ClusterIP Service:

- PostgreSQL 13: storage 300Gi, CPU 1000m-2000m, memory 1Gi-2Gi
- Redis 8.2: storage 50Gi, CPU 500m-1000m, memory 1Gi-2Gi, with AOF persistence enabled
- Qdrant 1.18.2: storage 20Gi, CPU 1000m-2000m, memory 2Gi-4Gi

Each middleware Deployment MUST support independent rolling restart without affecting other middleware services.

#### Scenario: PostgreSQL restarts independently

- **WHEN** `kubectl rollout restart deployment/postgres` is executed
- **THEN** only the PostgreSQL Pod restarts, Redis and Qdrant remain running
- **THEN** the PostgreSQL PVC data is retained across restart

#### Scenario: Redis restarts independently

- **WHEN** `kubectl rollout restart deployment/redis` is executed
- **THEN** only the Redis Pod restarts, other middleware unaffected
- **THEN** Redis data persists via AOF file on PVC

#### Scenario: Qdrant restarts independently

- **WHEN** `kubectl rollout restart deployment/qdrant` is executed
- **THEN** only the Qdrant Pod restarts, other middleware unaffected
- **THEN** vector data persists on PVC

### Requirement: Application Deployments

The system SHALL provide three application Deployments:

- **gm-frontend** (replicas=1): Nginx serving Vue SPA, CPU 100m-500m, memory 128Mi-256Mi, ephemeral storage 1Gi. Independent rolling restart.
- **gm-backend-api** (replicas=3): Uvicorn serving FastAPI with WebSocket support, CPU 1000m-2000m, memory 2Gi-4Gi, ephemeral storage 2Gi. Configured with uvicorn `--limit-max-connections 2000` and `--backlog 2048`.
- **gm-backend-worker** (replicas=1): Single Pod with two containers — scheduler (CPU 100m-500m, memory 256Mi-1Gi) and consumer (CPU 500m-1000m, memory 256Mi-1Gi), ephemeral storage 2Gi. initContainer runs `alembic upgrade head`.

The gm-backend-api and gm-backend-worker SHALL use the same Docker image tag for unified rolling upgrade.

#### Scenario: Frontend restarts independently

- **WHEN** `kubectl rollout restart deployment/gm-frontend` is executed
- **THEN** only the frontend Pod restarts, backend Pods unaffected

#### Scenario: Backend API and Worker upgrade together

- **WHEN** a new backend image tag is pushed
- **THEN** `kubectl set image deployment/gm-backend-api` and `kubectl set image deployment/gm-backend-worker` with the same tag
- **THEN** both Deployments roll out the new version

#### Scenario: WebSocket connection survives API rolling update

- **WHEN** gm-backend-api performs a rolling update with `maxUnavailable: 1`
- **THEN** at most 1 API Pod is unavailable at a time
- **THEN** WebSocket connections on remaining 2 Pods continue serving requests

#### Scenario: Database migration runs before worker starts

- **WHEN** gm-backend-worker Pod starts
- **THEN** the initContainer completes `alembic upgrade head` before scheduler and consumer containers start
- **THEN** if migration fails, the Pod does not start

### Requirement: Networking and Service Discovery

The system SHALL provide ClusterIP Services for all Deployments:

| Service | Port | sessionAffinity |
|---------|------|-----------------|
| postgres-svc | 5432 | None |
| redis-svc | 6379 | None |
| qdrant-svc | 6333 (gRPC), 6334 (HTTP) | None |
| gm-frontend-svc | 80 | None |
| gm-backend-api-svc | 8000 | ClientIP (86400s) |
| gm-backend-worker-svc | N/A (headless) | None |

The gm-backend-api-svc SHALL use `sessionAffinity: ClientIP` with a 86400-second timeout to maintain WebSocket connection consistency.

#### Scenario: WebSocket client routed consistently

- **WHEN** a client establishes a WebSocket connection through gm-backend-api-svc
- **THEN** all subsequent requests from the same client IP route to the same backend Pod

### Requirement: Configuration Management

The system SHALL separate configuration into a ConfigMap for non-sensitive values and a Secret for sensitive values.

- **ConfigMap** (`gmcs-config`): DATABASE_URL (excluding credentials), REDIS_URL, QDRANT_URL, QDRANT_PORT, APP_NAME, DEBUG, LLM_MODEL, LLM_BASE_URL, CORS_ORIGINS, WELCOME_MESSAGE
- **Secret** (`gmcs-secret`): SECRET_KEY, JWT_ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES, LLM_API_KEY, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, QDRANT_API_KEY, REDIS_PASSWORD

#### Scenario: Sensitive values are stored in Secret

- **WHEN** database credentials or API keys are needed by application containers
- **THEN** they MUST be injected from Secret via `env[].valueFrom.secretKeyRef`

### Requirement: Ingress Routing

The system SHALL provide an Ingress resource for unified HTTP access:

| Path | Backend Service | Port |
|------|----------------|------|
| `/` | gm-frontend-svc | 80 |
| `/api/*` | gm-backend-api-svc | 8000 |
| `/ws/*` | gm-backend-api-svc | 8000 |

#### Scenario: Frontend accessed via root path

- **WHEN** a browser requests `/`
- **THEN** the request is routed to gm-frontend-svc and serves the Vue SPA

#### Scenario: API requests proxied to backend

- **WHEN** a client requests `/api/health`
- **THEN** the request is routed to gm-backend-api-svc on port 8000
