# ![RealWorld Example App](logo.png)

> ### Django + HTMX codebase containing real world examples (CRUD, auth, advanced patterns, etc) that adheres to the [RealWorld](https://github.com/realworld-apps/realworld) spec.

### [RealWorld](https://github.com/realworld-apps/realworld)

A fullstack [RealWorld](https://github.com/realworld-apps/realworld) implementation (Medium clone) using **Django** for server-rendered HTML and **HTMX** for interactive elements — no API, no SPA.

#### Architecture

- **Views** use Django session auth, standard forms, and `@login_required`
- **HTMX** handles interactive elements: favorites, follows, comments, feed pagination/tab switching
- **E2E tests** validate the fullstack behavior via Playwright

#### Origin

Ported from [c4ffein/realworld-django-ninja](https://github.com/c4ffein/realworld-django-ninja), itself based on [Sean-Miningah/realWorld-DjangoRestFramework](https://github.com/Sean-Miningah/realWorld-DjangoRestFramework).

For more RealWorld implementations, see [codebase.show](https://codebase.show/projects/realworld).

## Usage

1. Clone with submodules and install dependencies

This project uses a Git submodule for static assets (CSS, icons, etc.) and the E2E test suite. You **must** initialize submodules when cloning:

```shell
git clone --recurse-submodules <repo-url>
cd realworld-django-htmx
make sync
bun install --frozen-lockfile
```

Use Python **3.12.16**, uv **0.13.12**, and Bun **1.4.5**. The Python version is
recorded in `.python-version`; uv and Bun versions are also declared in
`pyproject.toml` and `package.json`. Building psycopg2 locally requires a C compiler
and PostgreSQL client development headers (`libpq-dev` on Debian/Ubuntu).

`make sync` installs the committed `uv.lock` with `--locked`; JavaScript installs
use `bun.lock` with `--frozen-lockfile`. To change a dependency, update its exact
version in the manifest, regenerate the corresponding lockfile with the pinned
package manager, and run `make verify` and `make e2e`.

If you already cloned without `--recurse-submodules`, initialize them manually:

```shell
git submodule update --init --recursive
```

2. Apply migrations and run

```shell
# SQLite (development)
DEBUG=True make migrate
make run-debug

# PostgreSQL (production)
DATABASE_URL=postgresql://user:password@host:port/dbname make migrate
DATABASE_URL=postgresql://user:password@host:port/dbname ALLOWED_HOSTS=* make run
```

### Using Docker

```shell
docker compose up          # run
docker compose up --build  # rebuild and run
```

Compose runs Django's development server with `DEBUG=True` and uses PostgreSQL
for database writes. The standalone image starts Gunicorn with Django debug
mode off by default. WhiteNoise serves static files collected during the image
build.

Docker installs production Python dependencies directly from `uv.lock` using
`uv sync --locked`. Python, uv, and PostgreSQL images are pinned by version and
digest. Native packages come from the Debian snapshot dated December 3, 2026,
with explicit versions for the compiler, C headers, and PostgreSQL client library.
The virtual environment lives at `/opt/venv` so the Compose source mount does not
replace it. Update the image digests, snapshot, and native package pins together
when applying future security updates.

## Deploying to EKS

Point Argo CD at the `helm` directory. The chart deploys three Django replicas
behind a fixed NodePort Service. A separate infrastructure repository manages
the ALB, DNS, target group, and TLS. Set the Service's NodePort to match the
target group and enable Django's forwarded HTTPS handling when the ALB
terminates TLS.

The chart uses IRSA for AWS access and External Secrets Operator to supply
the PostgreSQL connection URL and Django signing key from AWS Secrets Manager.
The migration Job is opt-in. See the [Helm deployment guide](helm/README.md)
for configuration, ALB health checks, and migration instructions.

## Testing

| Command | Description |
|---------|-------------|
| `make test-django-fast` | Unit tests (in-memory SQLite, fast hasher) |
| `make test-django` | Unit tests (file-based SQLite) |
| `make e2e` | Playwright e2e tests (auto-starts server, needs bun) |
| `make verify` | Lint + type-check + unit tests |

### Current test status

- **Unit tests:** 4/4 passing — minimal, only covering internals hard to reach via browser (DB error parsing)
- **E2E tests:** 74/74 passing (65 API-only tests skipped) — the [RealWorld e2e suite](https://github.com/realworld-apps/realworld) is the primary test coverage for this project, validating views, forms, and models through real browser interactions

## Development

- `make lint` — auto-fix lint issues (ruff)
- `make lint-check` — check without fixing
- `make type-check` — run ty type checker
- `make clean` — remove `__pycache__` directories

## License

- Original code by [Sean-Miningah](https://github.com/Sean-Miningah/) under [MIT License](https://github.com/Sean-Miningah/realWorld-DjangoRestFramework/blob/master/LICENSE)
- Django Ninja port by [c4ffein](https://github.com/c4ffein/) under [MIT License](https://github.com/c4ffein/realworld-django-ninja/blob/master/LICENSE)
- HTMX port also under [MIT License](LICENSE)
