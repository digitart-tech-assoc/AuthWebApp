"""デプロイ前に未適用のマイグレーションを検出する check-migrations.sh のテスト（#381）

docker は、alembic の出力と終了コードを返すだけの偽のコマンドに差し替える。
実際の alembic の出力は test_schema_from_alembic.py で確認する。
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SECRET_URL = "postgresql://user:dummy-password@db.example.invalid:5432/postgres"

pytestmark = pytest.mark.skipif(
	sys.platform == "win32" or shutil.which("bash") is None,
	reason="bash が必要（Windows では WSL の bash が呼ばれることがあるため、CI で実行する）",
)

FAKE_DOCKER = """#!/bin/bash
echo "$*" >> "$FAKE_LOG"
case "$*" in
  *"current --check-heads") echo "$FAKE_CHECK_OUTPUT"; exit "$FAKE_CHECK_EXIT" ;;
  *"alembic current") echo "INFO  [alembic] log"; echo "$FAKE_CURRENT_OUTPUT" ;;
  *"alembic heads") echo "0002_new (head)" ;;
esac
"""


def _run(tmp_path, check_exit, check_output="", with_env=True, **extra_env):
	bin_dir = tmp_path / "bin"
	bin_dir.mkdir()
	docker = bin_dir / "docker"
	docker.write_text(FAKE_DOCKER, encoding="utf-8")
	docker.chmod(0o755)
	if with_env:
		(tmp_path / ".env").write_text(f"DATABASE_URL={SECRET_URL}\n", encoding="utf-8")
	log = tmp_path / "docker.log"
	log.touch()
	result = subprocess.run(
		["bash", str(REPO_ROOT / "check-migrations.sh"), "authwebapp-backend:v1"],
		cwd=tmp_path,
		env={
			"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
			"FAKE_LOG": str(log),
			"FAKE_CHECK_EXIT": str(check_exit),
			"FAKE_CHECK_OUTPUT": check_output,
			"FAKE_CURRENT_OUTPUT": "0001_old",
			**extra_env,
		},
		capture_output=True,
		text=True,
		encoding="utf-8",
	)
	return result.returncode, result.stdout + result.stderr, log.read_text(encoding="utf-8")


def test_passes_when_all_migrations_are_applied(tmp_path):
	code, _, calls = _run(tmp_path, 0)

	assert code == 0
	assert "authwebapp-backend:v1 alembic current --check-heads" in calls
	assert "upgrade" not in calls


def test_stops_and_shows_how_to_apply_when_migrations_are_pending(tmp_path):
	code, output, calls = _run(tmp_path, 255, "FAILED: Database is not on all head revisions")

	assert code == 1
	assert "0001_old" in output and "0002_new (head)" in output
	assert "INFO" not in output
	assert "docker run --rm --env-file .env authwebapp-backend:v1 alembic upgrade head" in output
	# 表示するだけで、適用はしない
	assert "upgrade" not in calls


@pytest.mark.parametrize(("allow", "expected"), [("", 1), ("false", 1), ("true", 0)])
def test_newer_db_needs_explicit_permission(tmp_path, allow, expected):
	# --check-heads の文言は、未適用のものがある場合と同じ
	code, output, _ = _run(
		tmp_path,
		255,
		"FAILED: Database is not on all head revisions",
		FAKE_CURRENT_OUTPUT="FAILED: Can't locate revision identified by '0099_future'",
		ALLOW_NEWER_DB=allow,
	)

	assert code == expected
	assert "upgrade head" not in output


def test_allow_newer_db_does_not_skip_pending_migrations(tmp_path):
	code, _, _ = _run(tmp_path, 255, "FAILED: Database is not on all head revisions", ALLOW_NEWER_DB="true")

	assert code == 1


def test_stops_without_leaking_details_when_check_fails(tmp_path):
	code, output, calls = _run(tmp_path, 1, f"OperationalError: could not connect: {SECRET_URL}")

	assert code == 1
	for secret in ("dummy-password", "db.example.invalid"):
		assert secret not in output
		assert secret not in calls


def test_stops_when_env_file_is_missing(tmp_path):
	code, _, calls = _run(tmp_path, 0, with_env=False)

	assert code == 1
	assert calls == ""


@pytest.mark.parametrize("name", ["deploy.sh", "deploy--no-cache.sh"])
def test_deploy_scripts_check_before_changing_production(name):
	text = (REPO_ROOT / name).read_text(encoding="utf-8")

	check = text.index("bash ./check-migrations.sh")
	assert "set -e" in text[:check]
	assert text.index("docker build") < check
	assert "microk8s" not in text[:check]
