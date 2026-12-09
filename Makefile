########################
# Variables

MEMDB := "file:memdb1?mode=memory&cache=shared"
SQLITE_TEST_ENV := DEBUG=True DATABASE_URL=$(MEMDB) USE_FAST_HASHER=True
DJANGO_TEST_ARGS := manage.py test apps helpers

.PHONY: help submodule sync run-debug run migrate test test-django test-django-fast coverage \
	lint lint-check type-check verify e2e clean

########################
# Django Project

help:
	@echo "Available commands:"
	@echo "  submodule"
	@echo "  sync"
	@echo "  run-debug"
	@echo "  run"
	@echo "  migrate"
	@echo "  test            - run Django tests on in-memory SQLite"
	@echo "  test-django     - run Django tests using DATABASE_URL or the default SQLite settings"
	@echo "  test-django-fast - run Django tests on in-memory SQLite with the fast hasher"
	@echo "  coverage       - run Django tests and report missing Python lines"
	@echo "  lint"
	@echo "  lint-check"
	@echo "  type-check"
	@echo "  verify"
	@echo "  e2e             - run e2e tests (auto-starts in-memory SQLite server)"
	@echo "  clean           - remove all __pycache__ directories"

submodule:
	git submodule init; git submodule update

sync:
	uv sync --locked --extra dev

run-debug:
	DEBUG=True uv run --locked python manage.py runserver 0.0.0.0:8000

migrate:
	uv run --locked python manage.py migrate

run:
	uv run --locked python manage.py runserver 0.0.0.0:8000

test: test-django-fast

test-django:
	DEBUG=True uv run --locked python $(DJANGO_TEST_ARGS)

test-django-fast:
	$(SQLITE_TEST_ENV) uv run --locked python $(DJANGO_TEST_ARGS)

coverage:
	$(SQLITE_TEST_ENV) uv run --locked --extra dev coverage run $(DJANGO_TEST_ARGS)
	uv run --locked --extra dev coverage report --show-missing

lint:
	uv run --locked ruff check --fix && uv run --locked ruff format

lint-check:
	uv run --locked ruff check --no-fix && uv run --locked ruff format --check

type-check:
	uv run --locked ty check

verify:
	$(MAKE) lint-check
	$(MAKE) type-check
	$(MAKE) test

e2e:
	cd playwright && API_MODE=false API_BASE=http://localhost:8000/api bun playwright test

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
