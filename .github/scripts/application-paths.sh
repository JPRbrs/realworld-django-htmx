# Source from Bash to use the same path filters for CI and image promotion.
application_paths=(
  apps config helpers static templates realworld playwright
  manage.py Makefile Dockerfile .dockerignore docker-compose.yml
  pyproject.toml uv.lock .python-version package.json bun.lock .gitmodules
  .github/workflows/ci.yml .github/scripts/application-paths.sh
)
