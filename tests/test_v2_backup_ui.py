"""Real WebView2 verification for the V2.0.2 backup and restore UI.

The harness uses a temporary SQLite database and a hidden pywebview window.
It is skipped when pywebview or WebView2 is unavailable.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "tests" / "frontend" / "backup_ui_verify.py"
REAL_DB = Path(os.environ.get("LOCALAPPDATA", "")) / "Hephaestus" / "hephaestus.db"


def _webview2_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        from desktop.runtime import read_webview2_version

        return bool(read_webview2_version())
    except Exception:
        return False


HAS_WEBVIEW = importlib.util.find_spec("webview") is not None
pytestmark = pytest.mark.skipif(
    not (HAS_WEBVIEW and _webview2_available()),
    reason="需要 pywebview 与 WebView2 Runtime 才能执行真实界面验证",
)


def _digest(path: Path) -> str | None:
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_backup_ui_create_verify_and_restore_with_confirmation() -> None:
    before = _digest(REAL_DB)
    root = Path(tempfile.mkdtemp(prefix="heph-backup-ui-test-"))
    try:
        completed = subprocess.run(
            [sys.executable, str(HARNESS), "--root", str(root)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        assert completed.returncode == 0, completed.stdout[-4000:] + completed.stderr[-4000:]
        result = json.loads(completed.stdout)
        assert result.get("error") is None, result.get("error")
        assert result["backup_items"] == 1
        assert result["ui"]["after_create"]["status"].startswith("已创建备份：")
        assert result["ui"]["after_verify"]["status"].startswith("完整性校验通过：")
        assert "恢复成功" in result["ui"]["after_restore_status"]["status"]
        assert "pre-restore-" in result["ui"]["after_restore_status"]["status"]
        assert result["restored_titles"] == ["UI 快照保留"]
        assert "UI 恢复后应消失" not in result["restored_titles"]
        assert result["ui"]["after_reload"]["modal"] is None
        assert _digest(REAL_DB) == before, "测试不得修改用户的真实数据库"
    finally:
        shutil.rmtree(root, ignore_errors=True)
