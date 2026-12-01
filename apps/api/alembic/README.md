# Database migrations

Alembic migrations are managed from the `apps/api` directory. The API models are loaded into
`Base.metadata` by `alembic/env.py`; set `DATABASE_URL` to override the local default in
`alembic.ini`.

## Local setup (PowerShell)

Start PostgreSQL from the repository root (the Docker Compose file publishes no host port by
default, so add a `ports: ["5432:5432"]` mapping to the postgres service if you want to connect
from a locally running Alembic process):

```powershell
# From the repository root
docker compose up -d postgres

# If PostgreSQL is exposed on localhost:5432:
cd apps/api
$env:DATABASE_URL = "postgresql+psycopg://appanonym:appanonym@localhost:5432/appanonym"

# Install API/dev dependencies if not already installed
python -m pip install -r requirements-dev.txt

# Check Alembic configuration
python -m alembic current
```

The repository's PostgreSQL initialization script creates the `citext` and `pgcrypto`
extensions for newly initialized Docker volumes. For an existing database or a database
created outside Docker, ensure the migration role can create extensions and run
`CREATE EXTENSION IF NOT EXISTS citext;` before applying the initial migration. Keep this
extension setup in the initial migration as well, so fresh databases are reproducible.

## Create and review the initial migration

Once PostgreSQL is reachable and the `citext` extension is available:

```powershell
python -m alembic revision --autogenerate -m "initial schema"
```

Review the generated file under `alembic/versions/` before applying it. In particular,
make sure it creates the `citext` extension before creating `users.email`, and inspect all
tables, indexes, foreign keys, and constraints. Autogenerate is a starting point, not a
substitute for reviewing the migration.

Apply and verify:

```powershell
python -m alembic upgrade head
python -m alembic current
python -m alembic check
```

To roll back the initial migration:

```powershell
python -m alembic downgrade base
```

Do not run `downgrade base` against a database containing data you need to keep.
