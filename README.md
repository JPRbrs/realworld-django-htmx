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

Point the dev Argo CD Application at the `helm` directory and load
[`values-dev.yaml`](helm/values-dev.yaml). The chart creates an Ingress and
the AWS Load Balancer Controller provisions an internal ALB with Django pod
IP targets. The initial `realworld.invalid` host is a bootstrap value while
the public HTTPS endpoint is set up.

External Secrets Operator supplies the PostgreSQL connection URL and Django
signing key from AWS Secrets Manager. The dev values require PostgreSQL TLS
and enable the migration Job before rollout. See the
[Helm deployment guide](helm/README.md) for the deployment settings.

## GitHub Actions

The [CI and release workflow](.github/workflows/ci.yml) runs for pull requests
targeting `main` and pushes to `main`, including PR merges. Application changes
first check that migrations are committed. When migration files change, CI
applies the base revision's migrations and then the candidate revision's
migrations to the same temporary PostgreSQL database. Once that job passes, CI
runs the Django suite on SQLite (`test-django-fast`) and PostgreSQL
(`test-django`), alongside `lint-check`, `type-check`, and `e2e`.

On `main`, passing application changes build an image and publish it to GHCR
under its commit SHA. The dev release pins a published digest in
`helm/values-dev.yaml`. A promotion commit updates the digest and migration
run ID together. It triggers chart checks without starting another image
build. Argo CD syncs the merged values, and the migration Job must succeed
before the Deployment updates.

Chart changes are checked with Helm dependency resolution, strict lint,
rendering and Kubernetes schema validation. If dependencies are added, include
`helm/Chart.lock` and configure any required chart repositories in CI. The
Helm job validates the default, migration-enabled, and dev renders.
Review the base-to-candidate manifest diffs in the workflow summary or download
the full `helm-manifests` artifact. Set the repository variable
`KUBERNETES_VERSION` to match EKS if it differs from the CI default of
`1.37.1`.

The workflow's built-in token publishes the image to GHCR. If the GHCR package
is private, configure a registry pull secret in the workload namespace.

## Testing

| Command | Description |
|---------|-------------|
| `make test` | Django unit and request tests on in-memory SQLite with the fast hasher |
| `make test-django-fast` | Same suite as `make test`, used by the SQLite CI check |
| `make test-django` | Django suite on the database selected by `DATABASE_URL`, with SQLite as the local default |
| `make coverage` | Fast Django suite with a Python line coverage report and missing line numbers |
| `make e2e` | Playwright e2e tests (auto-starts server, needs bun) |
| `make verify` | Lint, type-check, and `make test` |

The Django suite covers account and profile flows, article editing and feeds,
comment permissions, HTMX responses, and helper behavior. Playwright runs the
RealWorld browser suite from the checked-out submodule.

To print the Django coverage report in a disposable container, mount the
checkout read-only and keep the virtual environment and coverage data in
the container.

```sh
docker run --rm -v "$(pwd):/repo:ro" -w /repo \
  -e UV_PROJECT_ENVIRONMENT=/tmp/realworld-venv \
  -e COVERAGE_FILE=/tmp/realworld.coverage \
  -e PYTHONDONTWRITEBYTECODE=1 \
  python:3.12-slim sh -ec '
    apt-get update
    apt-get install -y --no-install-recommends build-essential libpq-dev
    pip install --no-cache-dir uv==0.13.12
    uv sync --locked --extra dev --no-install-project
    UV_NO_SYNC=1 make coverage
  '
```

## Development

- `make lint` — auto-fix lint issues (ruff)
- `make lint-check` — check without fixing
- `make type-check` — run ty type checker
- `make clean` — remove `__pycache__` directories

## License

- Original code by [Sean-Miningah](https://github.com/Sean-Miningah/) under [MIT License](https://github.com/Sean-Miningah/realWorld-DjangoRestFramework/blob/master/LICENSE)
- Django Ninja port by [c4ffein](https://github.com/c4ffein/) under [MIT License](https://github.com/c4ffein/realworld-django-ninja/blob/master/LICENSE)
- HTMX port also under [MIT License](LICENSE)
