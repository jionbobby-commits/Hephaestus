"""Hephaestus Windows 安装包集成测试。

这些测试直接驱动 Inno Setup 生成的安装程序，覆盖：
- 首次静默安装、开始菜单快捷方式、程序文件完整性；
- 安装后启动真实 EXE（headless 模式）并写入笔记；
- 覆盖升级不覆盖用户数据；
- 卸载后数据库保留；
- 重装后能读取旧数据。

运行前提：已构建 onedir 与对应的 Inno Setup 安装包。默认依次查找
dist/workspace-release-<VERSION>/、dist/release-candidate/v<VERSION>/ 的候选产物，
再回退到 dist/Hephaestus 和 dist/installer/Hephaestus-Setup-<VERSION>.exe；也可以用
HEPHAESTUS_TEST_ONEDIR / HEPHAESTUS_TEST_INSTALLER 显式指定本轮重建产物。
缺少产物时整体跳过，以便 CI 在没有 Windows 构建产物的环境下仍能运行其余测试。
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VERSION = (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
_LEGACY_ONEDIR = PROJECT_ROOT / "dist" / "Hephaestus" / "Hephaestus.exe"
_WORKSPACE_RELEASE = PROJECT_ROOT / "dist" / f"workspace-release-{VERSION}"
_WORKSPACE_ONEDIR = _WORKSPACE_RELEASE / "onedir" / "Hephaestus" / "Hephaestus.exe"
_RC_ONEDIR = (
    PROJECT_ROOT
    / "dist"
    / "release-candidate"
    / f"v{VERSION}"
    / "onedir"
    / "Hephaestus"
    / "Hephaestus.exe"
)
_LEGACY_INSTALLER = PROJECT_ROOT / "dist" / "installer" / f"Hephaestus-Setup-{VERSION}.exe"
_WORKSPACE_INSTALLER = _WORKSPACE_RELEASE / "installer" / f"Hephaestus-Setup-{VERSION}.exe"
_RC_INSTALLER = (
    PROJECT_ROOT
    / "dist"
    / "release-candidate"
    / f"v{VERSION}"
    / "installer"
    / f"Hephaestus-Setup-{VERSION}.exe"
)
# 跨版本升级测试的起始版本（历史正式产物，不覆盖）。
V2_0_0_INSTALLER = PROJECT_ROOT / "dist" / "installer" / "Hephaestus-Setup-2.0.0.exe"


def _artifact(env_name: str, legacy: Path, *candidates: Path) -> Path:
    override = os.environ.get(env_name)
    if override:
        return Path(override)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return legacy


ONEDIR_EXE = _artifact("HEPHAESTUS_TEST_ONEDIR", _LEGACY_ONEDIR, _WORKSPACE_ONEDIR, _RC_ONEDIR)
INSTALLER = _artifact("HEPHAESTUS_TEST_INSTALLER", _LEGACY_INSTALLER, _WORKSPACE_INSTALLER, _RC_INSTALLER)
REAL_DB = Path(os.environ.get("LOCALAPPDATA", "")) / "Hephaestus" / "hephaestus.db"
def _resolve_start_menu_dir() -> Path:
    """解析当前用户的开始菜单 Programs 目录。

    不能只依赖 %APPDATA%：精简环境或测试运行器可能没有设置该变量，
    而 Inno Setup 使用 Windows Shell API 写入快捷方式。这里优先调用
    SHGetFolderPathW(CSIDL_PROGRAMS)，失败时才退回环境变量。
    """
    if os.name == "nt":
        import ctypes

        buffer = ctypes.create_unicode_buffer(260)
        result = ctypes.windll.shell32.SHGetFolderPathW(None, 2, None, 0, buffer)
        if result == 0 and buffer.value:
            return Path(buffer.value)
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


START_MENU_DIR = _resolve_start_menu_dir()

pytestmark = pytest.mark.skipif(
    not INSTALLER.is_file() or not ONEDIR_EXE.is_file(),
    reason="需要先构建 onedir 与 dist/installer（或发布候选目录）中的安装包",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(args: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
    )


def _install_with(installer: Path, target: Path) -> subprocess.CompletedProcess[str]:
    # 卸载后立即重装时，Inno 的 Setup 互斥量偶尔尚未释放，会返回 4
    # （another instance of Setup is running）。这是有上限的瞬态等待，
    # 不是固定 sleep；超过窗口仍失败则保留真实退出码交给断言。
    completed = None
    for _ in range(20):
        completed = _run(
            [
                str(installer),
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/SP-",
                f"/DIR={target}",
                "/TASKS=",
            ]
        )
        if completed.returncode != 4:
            return completed
        time.sleep(0.5)
    assert completed is not None
    return completed


def _install(target: Path) -> subprocess.CompletedProcess[str]:
    return _install_with(INSTALLER, target)


def _uninstall(target: Path) -> subprocess.CompletedProcess[str]:
    # 覆盖安装后 Inno 可能生成 unins001.exe 等新名称，取编号最大的卸载程序。
    candidates = sorted(target.glob("unins*.exe"), key=lambda path: path.name)
    assert candidates, "安装目录缺少卸载程序"
    return _run([str(candidates[-1]), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start_app(exe: Path, data_dir: Path) -> tuple[subprocess.Popen[str], dict[str, object]]:
    port = _free_port()
    process = subprocess.Popen(
        [
            str(exe),
            "--headless",
            "--data-dir",
            str(data_dir),
            "--port",
            str(port),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    lines: queue.Queue[str] = queue.Queue()

    def reader() -> None:
        assert process.stdout is not None
        lines.put(process.stdout.readline())

    threading.Thread(target=reader, daemon=True).start()
    try:
        line = lines.get(timeout=90)
    except queue.Empty:  # pragma: no cover - 启动失败路径
        process.kill()
        raise AssertionError("打包后的 EXE 未在 90 秒内输出启动信息")
    assert line.strip(), "打包后的 EXE 未输出启动信息（可能窗口模式没有标准输出）"
    payload = json.loads(line)
    assert payload["ok"] is True, payload
    return process, payload


def _stop_app(process: subprocess.Popen[str]) -> None:
    assert process.stdin is not None
    process.stdin.write("stop\n")
    process.stdin.flush()
    assert process.wait(timeout=30) == 0


def _note_titles(base_url: str, keyword: str) -> list[str]:
    with httpx.Client(base_url=base_url, timeout=15) as client:
        response = client.get("/notes", params={"keyword": keyword})
        response.raise_for_status()
        return [item["title"] for item in response.json()["items"]]


def _shortcuts() -> list[Path]:
    return list(START_MENU_DIR.rglob("Hephaestus.lnk")) if START_MENU_DIR.is_dir() else []


def _wait_for_shortcuts(present: bool, timeout: float = 15.0) -> list[Path]:
    """等待安装/卸载产生的开始菜单快捷方式落盘。

    Inno Setup 在静默模式下会先返回进程，再异步完成 Shell 快捷方式写入；
    立即断言会形成竞态，因此这里做有上限的轮询，而不是固定 sleep。
    """
    deadline = time.monotonic() + timeout
    while True:
        found = _shortcuts()
        if bool(found) is present:
            return found
        if time.monotonic() >= deadline:
            return found
        time.sleep(0.2)


def _assert_shortcut_removed() -> None:
    leftovers = _wait_for_shortcuts(False)
    assert leftovers == [], f"卸载后仍存在开始菜单快捷方式: {leftovers}"


def test_first_install_launch_and_shortcut(tmp_path: Path) -> None:
    target = tmp_path / "app"
    data_dir = tmp_path / "data"
    real_before = _sha256(REAL_DB) if REAL_DB.is_file() else None

    completed = _install(target)
    assert completed.returncode == 0, completed.stderr
    installed_exe = target / "Hephaestus.exe"
    assert installed_exe.is_file()
    assert _sha256(installed_exe) == _sha256(ONEDIR_EXE), "安装包未包含与 onedir 构建一致的 EXE"
    assert (target / "_internal" / "static" / "index.html").is_file()
    assert (target / "docs" / "windows-desktop.md").is_file()
    assert (target / "VERSION").read_text(encoding="utf-8").strip() == VERSION

    shortcuts = _wait_for_shortcuts(True)
    assert shortcuts, "首次安装后没有创建开始菜单快捷方式"

    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        with httpx.Client(base_url=str(payload["url"]), timeout=15) as client:
            assert client.get("/health").json() == {"status": "ok"}
            created = client.post("/notes", json={"title": "首次安装验证", "content": "安装包启动成功"})
            assert created.status_code == 201, created.text
        assert (data_dir / "hephaestus.db").is_file()
    finally:
        _stop_app(process)

    if real_before is not None:
        assert _sha256(REAL_DB) == real_before, "安装或启动过程修改了真实用户数据库"

    completed = _uninstall(target)
    assert completed.returncode == 0, completed.stderr
    assert not (target / "Hephaestus.exe").exists()
    assert (data_dir / "hephaestus.db").is_file(), "卸载后临时用户数据库被删除"
    _assert_shortcut_removed()


def test_upgrade_uninstall_reinstall_keeps_data(tmp_path: Path) -> None:
    target = tmp_path / "app"
    data_dir = tmp_path / "data"
    real_before = _sha256(REAL_DB) if REAL_DB.is_file() else None

    completed = _install(target)
    assert completed.returncode == 0, completed.stderr
    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        with httpx.Client(base_url=str(payload["url"]), timeout=15) as client:
            created = client.post(
                "/notes",
                json={"title": "升级保留验证", "content": "升级、卸载、重装后仍应存在"},
            )
            assert created.status_code == 201, created.text
    finally:
        _stop_app(process)

    database = data_dir / "hephaestus.db"
    database_hash = _sha256(database)

    # 覆盖升级：同一 AppId、同一安装目录。
    completed = _install(target)
    assert completed.returncode == 0, completed.stderr
    assert _sha256(database) == database_hash, "升级安装修改了用户数据库"

    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        assert _note_titles(str(payload["url"]), "升级保留验证") == ["升级保留验证"]
    finally:
        _stop_app(process)

    completed = _uninstall(target)
    assert completed.returncode == 0, completed.stderr
    assert not (target / "Hephaestus.exe").exists()
    assert database.is_file(), "卸载删除了用户数据库"
    with sqlite3.connect(database) as connection:
        titles = [row[0] for row in connection.execute("select title from notes order by id")]
    assert "升级保留验证" in titles

    # 重装后读取旧数据。
    completed = _install(target)
    assert completed.returncode == 0, completed.stderr
    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        assert _note_titles(str(payload["url"]), "升级保留验证") == ["升级保留验证"]
    finally:
        _stop_app(process)

    if real_before is not None:
        assert _sha256(REAL_DB) == real_before, "安装/升级/卸载过程修改了真实用户数据库"

    assert _uninstall(target).returncode == 0


@pytest.mark.skipif(
    not V2_0_0_INSTALLER.is_file(),
    reason="需要本机保留 V2.0.0 正式安装包才能验证跨版本升级",
)
def test_v200_to_v201_upgrade_keeps_notes_tags_favorites(tmp_path: Path) -> None:
    """V2.0.0 -> 当前 RC 覆盖升级必须保留旧数据，且不触碰真实用户库。"""
    target = tmp_path / "app"
    data_dir = tmp_path / "data"
    real_before = _sha256(REAL_DB) if REAL_DB.is_file() else None

    completed = _install_with(V2_0_0_INSTALLER, target)
    assert completed.returncode == 0, completed.stderr
    assert (target / "VERSION").read_text(encoding="utf-8").strip() == "2.0.0"

    state_payload = {
        "notes": [
            {
                "id": "upgrade-note-1",
                "title": "V2.0.0 升级保留",
                "html": "<p>标签、收藏、回收站都应保留</p>",
                "tags": ["升级标签"],
                "fav": True,
                "trashed": False,
                "created": "2026-12-02T12:00:00.000Z",
                "updated": "2026-12-02T12:00:00.000Z",
            },
            {
                "id": "upgrade-note-trash",
                "title": "回收站保留",
                "html": "<p>trashed</p>",
                "tags": [],
                "fav": False,
                "trashed": True,
                "created": "2026-12-02T12:01:00.000Z",
                "updated": "2026-12-02T12:01:00.000Z",
            },
        ],
        "tags": [{"id": "升级标签", "name": "升级标签", "color": "#3fae71"}],
        "ui": {"theme": "dark", "layout": "list", "sort": "updated"},
    }

    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        with httpx.Client(base_url=str(payload["url"]), timeout=15) as client:
            created = client.post(
                "/notes",
                json={"title": "V2.0.0 升级保留", "content": "旧版本写入的笔记"},
            )
            assert created.status_code == 201, created.text
            note_id = created.json()["id"]
            favorite = client.patch(
                f"/notes/{note_id}", json={"is_favorite": True}
            )
            assert favorite.status_code == 200, favorite.text
            assert favorite.json()["is_favorite"] is True
            saved = client.put("/api/state", json=state_payload)
            assert saved.status_code == 200, saved.text
    finally:
        _stop_app(process)

    database = data_dir / "hephaestus.db"
    assert database.is_file(), "V2.0.0 没有创建用户数据库"
    database_hash = _sha256(database)

    # 同一 AppId、同一安装目录的覆盖升级。
    completed = _install(target)
    assert completed.returncode == 0, completed.stderr
    assert (target / "VERSION").read_text(encoding="utf-8").strip() == VERSION
    assert _sha256(database) == database_hash, "V2.0.0 -> 当前 RC 升级修改了用户数据库"

    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        with httpx.Client(base_url=str(payload["url"]), timeout=15) as client:
            listed = client.get("/notes", params={"keyword": "V2.0.0 升级保留"})
            assert listed.status_code == 200, listed.text
            items = listed.json()["items"]
            assert [item["title"] for item in items] == ["V2.0.0 升级保留"]
            assert items[0]["is_favorite"] is True

            restored = client.get("/api/state")
            assert restored.status_code == 200, restored.text
            body = restored.json()
            assert body["initialized"] is True
            state = body["state"]
            titles = [note["title"] for note in state["notes"]]
            assert "V2.0.0 升级保留" in titles
            assert "回收站保留" in titles
            trashed = [n for n in state["notes"] if n["title"] == "回收站保留"][0]
            assert trashed["trashed"] is True
            assert state["tags"] == state_payload["tags"]
            assert state["ui"] == state_payload["ui"]
    finally:
        _stop_app(process)

    assert _uninstall(target).returncode == 0
    assert database.is_file(), "卸载删除了升级后的用户数据库"
    with sqlite3.connect(database) as connection:
        titles = [row[0] for row in connection.execute("select title from notes order by id")]
    assert "V2.0.0 升级保留" in titles

    # 重新安装后仍能读取升级后的数据。
    completed = _install(target)
    assert completed.returncode == 0, completed.stderr
    process, payload = _start_app(target / "Hephaestus.exe", data_dir)
    try:
        assert _note_titles(str(payload["url"]), "V2.0.0 升级保留") == ["V2.0.0 升级保留"]
    finally:
        _stop_app(process)

    if real_before is not None:
        assert _sha256(REAL_DB) == real_before, "跨版本升级过程修改了真实用户数据库"
    assert _uninstall(target).returncode == 0
