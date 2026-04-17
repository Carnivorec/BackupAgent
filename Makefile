.PHONY: lint test typecheck format dev clean validate all

lint:
	uv run ruff check src/ tests/

format:
	uv run ruff format src/ tests/

typecheck:
	uv run mypy --strict src/

test:
	uv run pytest tests/ -v --tb=short

test-cov:
	uv run pytest tests/ -v --cov=backup_agent --cov-report=term-missing --cov-report=html

dev:
	uv run backup-agent run --config deploy/config.example.toml

validate:
	uv run backup-agent validate --config deploy/config.example.toml

clean:
	python - <<'PY'
from pathlib import Path
import shutil
delete_dir = Path('.delete')
delete_dir.mkdir(exist_ok=True)
for folder in ['.mypy_cache', '.pytest_cache', '.ruff_cache', 'htmlcov']:
    path = Path(folder)
    if path.exists():
        shutil.move(str(path), str(delete_dir / path.name))
coverage = Path('.coverage')
if coverage.exists():
    shutil.move(str(coverage), str(delete_dir / coverage.name))
PY

all: format lint typecheck test
