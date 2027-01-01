"""自动化入口必须显式选择隔离数据目录，不能静默回落到真实用户配置。

所有路径均在 pytest 临时目录内；不读取或写入真实用户目录。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXIT_ISOLATION_REQUIRED = 2
ERROR_CODE = "explicit_data_dir_required"


def _synthetic_env(tmp_path: Path) -> dict[str, str]:
    """构造虚构 LOCALAPPDATA，同时隔离调用者可能遗留的所有 Hephaestus 覆盖项。"""
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("HEPHAESTUS_")}
    env["LOCALAPPDATA"] = str(tmp_path / "虚构 LocalAppData")
    env["PYTHONUTF8"] = "1"
    return env


def _run_entry(
    args: list[str],
    env: dict[str, str],
    *,
    input_text: str | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    if cwd is not None:
        # 空白路径在旧实现中会被 Path 归一化成 cwd；在一次性工作目录内用源码复现。
        env = dict(env)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(PROJECT_ROOT), env.get("PYTHONPATH", "")]))
    return subprocess.run(
        [sys.executable, "-m", "desktop.main", *args],
        cwd=str(cwd or PROJECT_ROOT),
        env=env,
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def _assert_isolation_error(text: str) -> None:
    assert "--data-dir" in text
    assert "显式" in text and "隔离" in text


def _clear_desktop_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.upper().startswith("HEPHAESTUS_"):
            monkeypatch.delenv(name, raising=False)


def test_self_test_without_explicit_data_dir_does_not_create_profile(tmp_path: Path) -> None:
    report_path = tmp_path / "self-test-report.json"
    env = _synthetic_env(tmp_path)
    completed = _run_entry(["--self-test", str(report_path)], env)

    assert completed.returncode == EXIT_ISOLATION_REQUIRED, completed.stderr
    _assert_isolation_error(completed.stderr)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["code"] == ERROR_CODE
    assert report["db"] is None and report["log"] is None
    assert report["health"] is False and report["url"] is None
    _assert_isolation_error(report["error"])
    assert not (tmp_path / "虚构 LocalAppData").exists()


@pytest.mark.parametrize("root", [None, "", "   ", Path("   ")])
def test_resolver_rejects_missing_or_blank_path(root: str | Path | None, tmp_path: Path) -> None:
    from desktop.paths import ExplicitDataDirRequiredError, resolve_automation_paths

    with pytest.raises(ExplicitDataDirRequiredError, match="--data-dir"):
        resolve_automation_paths(root)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_data_dir_cannot_select_workdir_for_self_test(tmp_path: Path, blank: str) -> None:
    workdir = tmp_path / "isolated working directory"
    workdir.mkdir()
    report_path = tmp_path / "blank-report.json"

    completed = _run_entry(
        ["--self-test", str(report_path), "--data-dir", blank],
        _synthetic_env(tmp_path),
        input_text="stop\n",
        cwd=workdir,
    )

    assert completed.returncode == EXIT_ISOLATION_REQUIRED, completed.stdout + completed.stderr
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is False and report["code"] == ERROR_CODE
    assert report["db"] is None and report["log"] is None
    assert list(workdir.iterdir()) == []
    assert not (tmp_path / "虚构 LocalAppData").exists()


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_data_dir_cannot_select_workdir_for_headless(tmp_path: Path, blank: str) -> None:
    workdir = tmp_path / "isolated working directory"
    workdir.mkdir()

    completed = _run_entry(
        ["--headless", "--data-dir", blank],
        _synthetic_env(tmp_path),
        input_text="stop\n",
        cwd=workdir,
    )

    assert completed.returncode == EXIT_ISOLATION_REQUIRED, completed.stdout + completed.stderr
    payload = json.loads(completed.stdout.strip())
    assert payload["ok"] is False and payload["code"] == ERROR_CODE
    assert list(workdir.iterdir()) == []
    assert not (tmp_path / "虚构 LocalAppData").exists()


def test_headless_without_explicit_data_dir_does_not_create_profile(tmp_path: Path) -> None:
    completed = _run_entry(["--headless"], _synthetic_env(tmp_path), input_text="stop\n")

    assert completed.returncode == EXIT_ISOLATION_REQUIRED, completed.stderr
    payload = json.loads(completed.stdout.strip())
    assert payload["ok"] is False and payload["code"] == ERROR_CODE
    _assert_isolation_error(payload["error"])
    assert not (tmp_path / "虚构 LocalAppData").exists()


def test_automation_does_not_accept_environment_as_explicit_flag(tmp_path: Path) -> None:
    inherited = tmp_path / "继承变量指定的目录"
    env = _synthetic_env(tmp_path)
    env["HEPHAESTUS_DATA_DIR"] = str(inherited)
    report_path = tmp_path / "report.json"

    completed = _run_entry(["--self-test", str(report_path)], env)

    assert completed.returncode == EXIT_ISOLATION_REQUIRED, completed.stderr
    assert json.loads(report_path.read_text(encoding="utf-8"))["code"] == ERROR_CODE
    assert not inherited.exists()
    assert not (tmp_path / "虚构 LocalAppData").exists()


def test_direct_self_test_guard_runs_before_logging_or_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import desktop.main as desktop_main

    _clear_desktop_env(monkeypatch)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "虚构 LocalAppData"))
    called: list[str] = []
    monkeypatch.setattr(desktop_main, "setup_logging", lambda *_args: called.append("logging"))
    monkeypatch.setattr(desktop_main, "prepare_environment", lambda *_args, **_kwargs: called.append("prepare"))
    monkeypatch.setattr(desktop_main, "BackendServer", lambda *_args, **_kwargs: called.append("backend"))
    report_path = tmp_path / "direct-report.json"

    assert desktop_main.run_self_test(desktop_main.parse_args(["--self-test", str(report_path)])) == EXIT_ISOLATION_REQUIRED

    assert called == []
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is False and report["code"] == ERROR_CODE
    assert not (tmp_path / "虚构 LocalAppData").exists()


def test_direct_headless_guard_runs_before_logging_or_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import desktop.main as desktop_main

    _clear_desktop_env(monkeypatch)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "虚构 LocalAppData"))
    called: list[str] = []
    monkeypatch.setattr(desktop_main, "setup_logging", lambda *_args: called.append("logging"))
    monkeypatch.setattr(desktop_main, "prepare_environment", lambda *_args, **_kwargs: called.append("prepare"))
    monkeypatch.setattr(desktop_main, "BackendServer", lambda *_args, **_kwargs: called.append("backend"))

    assert desktop_main.run_headless(desktop_main.parse_args(["--headless"])) == EXIT_ISOLATION_REQUIRED

    assert called == []
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is False and payload["code"] == ERROR_CODE
    assert not (tmp_path / "虚构 LocalAppData").exists()


def test_explicit_temporary_profile_ignores_all_inherited_defaults(tmp_path: Path) -> None:
    env = _synthetic_env(tmp_path)
    inherited = tmp_path / "继承数据"
    inherited_secret = tmp_path / "继承密钥"
    selected = tmp_path / "隔离 配置"
    report_path = tmp_path / "explicit-report.json"
    env.update(
        {
            "HEPHAESTUS_DATA_DIR": str(inherited),
            "HEPHAESTUS_SECRET_DIR": str(inherited_secret),
            "HEPHAESTUS_DATABASE_URL": "sqlite:///" + (tmp_path / "inherited.db").as_posix(),
            "HEPHAESTUS_ATTACHMENT_DIR": str(tmp_path / "inherited-attachments"),
        }
    )

    completed = _run_entry(["--self-test", str(report_path), "--data-dir", str(selected)], env)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is True and report["health"] is True and report["error"] is None
    assert Path(report["db"]) == selected.resolve() / "hephaestus.db"
    assert Path(report["log"]).is_relative_to(selected.resolve())
    assert Path(report["log"]).is_file() and Path(report["db"]).is_file()
    assert not inherited.exists() and not inherited_secret.exists()
    assert not (tmp_path / "inherited.db").exists() and not (tmp_path / "inherited-attachments").exists()
    assert not (tmp_path / "虚构 LocalAppData").exists()
