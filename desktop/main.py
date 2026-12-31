"""Hephaestus V3.0.0 RC1 Windows 桌面端入口。

启动流程：
1. 检测 Microsoft WebView2 Runtime，缺失时给出中文安装指引并退出；
2. 准备用户数据目录（%LOCALAPPDATA%\\Hephaestus）并设置数据库环境变量；
3. 单实例互斥量检查，避免重复启动多个后端；
4. 在后台线程启动 FastAPI（仅 127.0.0.1，随机可用端口）；
5. 轮询 /health 直到就绪（超时则提示错误）；
6. 使用 pywebview 打开独立窗口加载原有前端页面；
7. 关闭窗口时先留出前端状态写入时间，再优雅停止本地服务。
"""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
import os
import secrets
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlsplit

from desktop import __version__
from desktop.dialogs import show_error, show_info
from desktop.legacy import LegacyImportError, auto_import_legacy, import_database
from desktop.maintenance import AttachmentMaintenanceService
from desktop.paths import (
    AppPaths,
    ExplicitDataDirRequiredError,
    resolve_automation_paths,
    resolve_paths,
)
from desktop.server import BackendServer, BackendStartError, health_url, watch_backend
from desktop.single_instance import SingleInstance
from desktop import server as server_module
from desktop.runtime import (
    WEBVIEW2_DOWNLOAD_URL,
    WebView2MissingError,
    read_webview2_version,
    require_webview2,
    show_webview2_missing_dialog,
)

LOGGER = logging.getLogger("hephaestus.desktop")


def emit_line(text: str) -> None:
    """向标准输出写一行；窗口模式（console=False）下 stdout 为 None 时退回日志。"""
    stream = sys.stdout if sys.stdout is not None else getattr(sys, "__stdout__", None)
    if stream is not None:
        try:
            stream.write(text + "\n")
            stream.flush()
            return
        except (OSError, ValueError):
            pass
    LOGGER.info(text)


def emit_json(payload: dict) -> None:
    emit_line(json.dumps(payload, ensure_ascii=False))


def setup_logging(log_file: Path) -> None:
    """只配置桌面端相关 logger，不影响宿主（例如 pytest）的日志配置。"""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    file_handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    for name in ("hephaestus", "uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        logger.handlers[:] = [file_handler, console]
        logger.propagate = False


def assert_safe_database_location(db_path: Path) -> None:
    """禁止把数据库写进 PyInstaller 临时目录或只读的程序目录。"""
    if not getattr(sys, "frozen", False):
        return
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        temp_root = Path(meipass).resolve()
        try:
            db_path.resolve().relative_to(temp_root)
        except ValueError:
            pass
        else:
            raise RuntimeError(f"数据库路径位于打包临时目录，已中止启动: {db_path}")


SQLITE_HEADER = b"SQLite format 3\x00"


def assert_readable_database(db_path: Path) -> None:
    """Fail fast with a clear message for an unusable database file.

    This is intentionally read-only: a corrupt database is never deleted,
    truncated or recreated. Recovery belongs to the backup/restore flow.
    """
    if not db_path.exists():
        return
    if not db_path.is_file():
        raise RuntimeError(f"数据库路径不是文件: {db_path}")
    if db_path.stat().st_size == 0:
        return
    with db_path.open("rb") as handle:
        header = handle.read(16)
    if header != SQLITE_HEADER:
        raise RuntimeError(
            f"数据库文件无法识别（文件头不是 SQLite）: {db_path}。"
            " 原文件已保留，请从 backups 目录恢复或联系支持。"
        )


def ensure_capability_token() -> str:
    """Create the per-launch capability token before the backend is imported.

    The token stays in this process and in the native bridge. It is never
    written to logs, the database, URL or the frontend static files.
    """
    token = os.environ.get("HEPHAESTUS_AI_TOKEN", "").strip()
    if len(token) < 32:
        token = secrets.token_urlsafe(48)
        os.environ["HEPHAESTUS_AI_TOKEN"] = token
    return token


class DesktopBridge:
    """Minimal pywebview bridge for the trusted local page."""

    def __init__(
        self,
        token: str,
        maintenance_service: AttachmentMaintenanceService | None = None,
    ) -> None:
        self._token = token
        self._maintenance = (
            maintenance_service
            if maintenance_service is not None
            else AttachmentMaintenanceService()
        )

    def capability_token(self) -> str:
        return self._token

    def export_notes(self, ids: list[str] | None = None, trashed: bool = False) -> dict:
        """Save an export to the location selected in the native dialog."""
        import shutil
        import webview
        from contextlib import contextmanager
        from app.v2.db import get_v2_session
        from app.v2.note_export import build_export

        try:
            selected = webview.windows[0].create_file_dialog(
                webview.SAVE_DIALOG, save_filename="Hephaestus-Export.zip",
                file_types=("ZIP archive (*.zip)",),
            )
            if not selected:
                return {"status": "cancelled"}
            destination = selected[0] if isinstance(selected, (tuple, list)) else selected
            with contextmanager(get_v2_session)() as session:
                archive, summary = build_export(session, ids=ids, trashed=trashed)
            with archive, open(destination, "wb") as output:
                shutil.copyfileobj(archive, output, 1024 * 1024)
            return {"status": "complete", "location": str(destination), "summary": summary}
        except Exception:
            LOGGER.exception("Note export failed")
            return {"status": "error", "message": "导出失败，请检查笔记和可用磁盘空间。"}

    def attachment_maintenance_overview(self) -> dict:
        return self._maintenance.overview()

    def attachment_maintenance_job_status(self, job_id: str | None = None) -> dict:
        return self._maintenance.status(job_id)

    def attachment_maintenance_scan(self) -> dict:
        return self._maintenance.scan()

    def attachment_maintenance_clean(self, confirm_token: str, confirm_word: str) -> dict:
        return self._maintenance.clean(confirm_token, confirm_word)

    def attachment_maintenance_recover(self, confirm_word: str) -> dict:
        return self._maintenance.recover(confirm_word)

    def attachment_maintenance_restore(self, operation_id: str, confirm_word: str) -> dict:
        return self._maintenance.restore(operation_id, confirm_word)

    def attachment_maintenance_purge(self, confirm_word: str) -> dict:
        return self._maintenance.purge(confirm_word)

    def open_external(self, url: str) -> bool:
        """Open an http(s) link in the user's browser, never inside the app."""
        raw = str(url or "").strip()
        if not raw:
            return False
        try:
            parts = urlsplit(raw)
        except ValueError:
            return False
        if parts.scheme.lower() not in {"http", "https"}:
            return False
        if not parts.netloc or parts.username or parts.password:
            return False
        try:
            return bool(webbrowser.open(raw, new=2))
        except Exception:
            LOGGER.warning("打开外部链接失败（未记录链接内容）")
            return False


def prepare_environment(
    paths: AppPaths,
    import_db: Path | None = None,
    allow_auto_import: bool = True,
) -> AppPaths:
    paths.ensure()
    assert_safe_database_location(paths.db_path)
    assert_readable_database(paths.db_path)
    os.environ["HEPHAESTUS_DATABASE_URL"] = paths.database_url
    os.environ["HEPHAESTUS_ATTACHMENT_DIR"] = str(paths.attachments_dir)
    # 显式选定的数据目录也必须拥有自己的 API Key 存储。只切换数据库/附件，
    # 会让 --data-dir 配置的 Provider 读写默认用户目录（或继承的覆盖路径）。
    os.environ["HEPHAESTUS_DATA_DIR"] = str(paths.root)
    os.environ["HEPHAESTUS_SECRET_DIR"] = str(paths.secrets_dir)
    os.environ["HEPHAESTUS_DESKTOP"] = "1"
    ensure_capability_token()
    if import_db is not None:
        backup = import_database(import_db, paths)
        LOGGER.info("已导入指定数据库: source=%s target=%s backup=%s", import_db, paths.db_path, backup)
    elif allow_auto_import:
        try:
            auto_import_legacy(paths)
        except LegacyImportError as exc:
            LOGGER.warning("旧数据库自动导入已跳过: %s", exc)
    LOGGER.info("用户数据目录: %s", paths.root)
    LOGGER.info("数据库文件: %s", paths.db_path)
    LOGGER.info("附件目录: %s", paths.attachments_dir)
    return paths


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="Hephaestus", description="Hephaestus 本地笔记桌面版")
    parser.add_argument("--data-dir", type=Path, default=None, help="显式指定数据目录（正常桌面启动默认 %%LOCALAPPDATA%%\\Hephaestus；headless/self-test 必须指定隔离临时目录）")
    parser.add_argument("--port", type=int, default=None, help="指定后端端口（默认自动选择空闲端口）")
    parser.add_argument("--import-db", type=Path, default=None, help="启动前把指定 SQLite 数据库复制到用户数据目录")
    parser.add_argument("--startup-timeout", type=float, default=25.0, help="等待健康检查的超时秒数")
    parser.add_argument("--headless", action="store_true", help="仅启动本地后端，不打开窗口（必须同时显式指定 --data-dir 临时目录）")
    parser.add_argument(
        "--check-runtime",
        nargs="?",
        const="",
        default=None,
        metavar="REPORT",
        help="检查 WebView2 Runtime 并输出 JSON；可把报告写入指定文件（不启动窗口）",
    )
    parser.add_argument("--self-test", type=Path, default=None, metavar="REPORT", help="启动后端并自检，把 JSON 报告写入指定文件后退出（必须同时显式指定 --data-dir 临时目录）")
    parser.add_argument("--version", action="store_true", help="输出版本号后退出")
    return parser.parse_args(argv)


def run_check_runtime(report_path: str | None = None) -> int:
    """输出 WebView2 Runtime 检测结果，供安装程序和故障排查使用。"""
    version = read_webview2_version()
    payload = {
        "ok": bool(version),
        "version": __version__,
        "frozen": bool(getattr(sys, "frozen", False)),
        "webview2": version,
        "download_url": WEBVIEW2_DOWNLOAD_URL,
    }
    if report_path:
        target = Path(report_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    emit_json(payload)
    return 0 if version else 3


def run_headless(args: argparse.Namespace) -> int:
    # 自检/脚本模式不能因为漏写参数而回落到真实 LOCALAPPDATA 或继承的环境变量。
    try:
        paths = resolve_automation_paths(args.data_dir)
    except ExplicitDataDirRequiredError as exc:
        emit_json({"ok": False, "code": "explicit_data_dir_required", "error": str(exc)})
        return 2
    try:
        if not args.version:
            setup_logging(paths.log_file)
            prepare_environment(paths, import_db=args.import_db)
    except Exception as exc:  # noqa: BLE001 - 必须用 JSON 报告启动前失败，而不是 traceback
        payload = {
            "ok": False,
            "code": "startup_failed",
            "error": str(exc),
            "db": str(paths.db_path),
            "log": str(paths.log_file),
        }
        LOGGER.error("启动准备失败: %s", exc)
        emit_json(payload)
        return 1
    backend = BackendServer(port=args.port, startup_timeout=args.startup_timeout)
    try:
        url = backend.start()
    except BackendStartError as exc:
        LOGGER.error("后端启动失败: %s", exc)
        emit_json({"ok": False, "code": "backend_start_failed", "error": str(exc), "db": str(paths.db_path)})
        return 1
    except Exception as exc:  # noqa: BLE001 - 导入失败等也要给出稳定错误
        LOGGER.exception("后端初始化异常")
        emit_json({"ok": False, "code": "backend_start_failed", "error": str(exc), "db": str(paths.db_path)})
        return 1
    emit_json({"ok": True, "url": url, "db": str(paths.db_path), "log": str(paths.log_file)})
    try:
        for line in sys.stdin:
            if line.strip().lower() in {"stop", "quit", "exit"}:
                break
    except KeyboardInterrupt:  # pragma: no cover - 交互式退出
        pass
    finally:
        backend.stop()
    return 0


def run_self_test(args: argparse.Namespace) -> int:
    """打包后的可执行文件自检：真实启动后端、检查健康接口与数据库文件。"""
    import importlib.metadata as metadata

    target = Path(args.self_test)
    try:
        paths = resolve_automation_paths(args.data_dir)
    except ExplicitDataDirRequiredError as exc:
        report = {
            "ok": False,
            "code": "explicit_data_dir_required",
            "frozen": bool(getattr(sys, "frozen", False)),
            "db": None,
            "log": None,
            "url": None,
            "health": False,
            "webview": None,
            "webview2": None,
            "error": str(exc),
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"自检未启动：{exc}", file=sys.stderr)
        return 2
    setup_logging(paths.log_file)
    report: dict[str, object] = {
        "ok": False,
        "frozen": bool(getattr(sys, "frozen", False)),
        "db": str(paths.db_path),
        "log": str(paths.log_file),
        "url": None,
        "health": False,
        "webview": None,
        "webview2": read_webview2_version(),
        "error": None,
    }
    backend = BackendServer(port=args.port, startup_timeout=args.startup_timeout)
    try:
        prepare_environment(paths, import_db=args.import_db)
        url = backend.start()
        report["url"] = url
        report["health"] = server_module.check_health(server_module.health_url(backend.host, backend.port))
        try:
            report["webview"] = metadata.version("pywebview")
        except metadata.PackageNotFoundError:
            # 自检的核心是后端与数据库；Web 版/CI 环境可能没有安装桌面运行库
            report["webview"] = None
        report["ok"] = bool(report["health"]) and paths.db_path.is_file()
    except Exception as exc:  # noqa: BLE001 - 自检需要把所有失败写入报告
        report["error"] = f"{type(exc).__name__}: {exc}"
        LOGGER.exception("self-test 失败")
    finally:
        backend.stop()

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    LOGGER.info("self-test 结果: %s", report)
    return 0 if report["ok"] else 1


def run_window(args: argparse.Namespace) -> int:
    paths = resolve_paths(args.data_dir)
    try:
        setup_logging(paths.log_file)
    except Exception as exc:  # noqa: BLE001 - 数据目录不可写时给出明确中文提示
        show_error(
            "Hephaestus 启动失败",
            f"无法创建用户数据目录或日志文件：\n{paths.root}\n\n{exc}",
        )
        return 1
    try:
        webview2_version = require_webview2()
    except WebView2MissingError:
        LOGGER.error("未检测到 Microsoft WebView2 Runtime，无法打开窗口")
        show_webview2_missing_dialog()
        return 2
    LOGGER.info("WebView2 Runtime 版本: %s", webview2_version)

    import webview  # 仅在窗口模式导入；此时已确认运行时可用的概率最高

    # pywebview 默认会静默取消所有 WebView2 下载。附件下载和批量导出使用
    # 浏览器 blob 下载；启用后由 pywebview 弹出系统“另存为”对话框并写入
    # 用户选择的路径。必须在窗口启动前设置。
    webview.settings["ALLOW_DOWNLOADS"] = True

    guard = SingleInstance()
    if not guard.acquire():
        LOGGER.info("检测到已有实例，放弃重复启动")
        show_info("Hephaestus", "Hephaestus 已在运行。\n请切换到已打开的窗口。")
        return 0

    backend = BackendServer(port=args.port, startup_timeout=args.startup_timeout)
    window = None
    maintenance_service: AttachmentMaintenanceService | None = None
    watch_stop = threading.Event()
    try:
        prepare_environment(paths, import_db=args.import_db)
        try:
            url = backend.start()
        except BackendStartError as exc:
            LOGGER.exception("本地服务启动失败")
            show_error(
                "Hephaestus 启动失败",
                f"本地服务未能启动。\n\n{exc}\n\n日志文件：{paths.log_file}",
            )
            return 1

        page_url = f"{url}?desktop=1"
        maintenance_service = AttachmentMaintenanceService()
        window = webview.create_window(
            "Hephaestus",
            page_url,
            js_api=DesktopBridge(
                os.environ["HEPHAESTUS_AI_TOKEN"],
                maintenance_service,
            ),
            width=1280,
            height=820,
            min_size=(960, 600),
            resizable=True,
            background_color="#0f1115",
        )

        def on_loaded() -> None:
            try:
                title = window.evaluate_js("document.title")
            except Exception:  # noqa: BLE001 - 仅用于日志
                title = "?"
            LOGGER.info("桌面窗口已连接本地服务: url=%s document.title=%s", page_url, title)

        closing_state = {"flushing": False}

        def flush_state_and_close() -> None:
            """在工作线程里等待维护操作、触发前端保存再关闭，避免阻塞 WinForms 消息循环。"""
            # 先等待已开始的附件维护操作结束，避免独占数据库锁阻塞最后一次状态保存，
            # 也避免窗口销毁中断写前日志、隔离或恢复流程。
            maintenance_service.wait_until_idle()
            try:
                window.evaluate_js("window.dispatchEvent(new Event('pagehide'))")
            except Exception:  # noqa: BLE001 - 窗口可能已经被用户关闭
                LOGGER.debug("关闭前触发 pagehide 失败", exc_info=True)
            # 前端 store.save() 有 350ms 防抖，这里留出足够时间让最后一次写入落到后端。
            time.sleep(0.9)
            LOGGER.info("前端状态写入等待结束，销毁窗口")
            try:
                window.destroy()
            except Exception:  # noqa: BLE001 - 窗口可能已经销毁
                LOGGER.debug("销毁窗口失败", exc_info=True)

        def on_closing() -> bool:
            if closing_state["flushing"]:
                return True
            closing_state["flushing"] = True
            # 关闭流程开始后立即停止健康巡检，并拒绝新的附件维护操作；
            # 已启动的操作由后台关闭线程等待结束后再销毁窗口。
            maintenance_service.begin_shutdown()
            watch_stop.set()
            LOGGER.info("收到窗口关闭事件，等待前端状态写入后停止本地服务")
            threading.Thread(
                target=flush_state_and_close,
                name="hephaestus-close",
                daemon=True,
            ).start()
            # 先取消本次关闭，等后台线程完成状态写入后再主动销毁窗口，
            # 否则在 WinForms 的 UI 线程里调用 evaluate_js 会与 WebView2 消息循环互相等待。
            return False

        window.events.loaded += on_loaded
        window.events.closing += on_closing
        # 明确传入 /health，并让巡检同时跟踪后端线程是否存活。
        # startup_grace 覆盖 WebView2 首次初始化较慢的机器；即使巡检在
        # 窗口加载前开始，也不会因初始化负载而误报。
        watch_backend(
            health_url(backend.host, backend.port),
            lambda reason: show_error("Hephaestus 后端异常", f"{reason}\n\n日志文件：{paths.log_file}"),
            backend=backend,
            stop_event=watch_stop,
            startup_grace=5.0,
        )
        LOGGER.info("打开桌面窗口: %s", page_url)
        webview.start(debug=False, private_mode=False)
        LOGGER.info("窗口已关闭")
        return 0
    except Exception as exc:  # noqa: BLE001 - 任何 UI 初始化失败都要给出明确提示
        LOGGER.exception("桌面窗口启动失败")
        show_error(
            "Hephaestus 启动失败",
            f"无法打开桌面窗口：{exc}\n\n请确认已安装 Microsoft Edge WebView2 Runtime。\n日志文件：{paths.log_file}",
        )
        return 1
    finally:
        watch_stop.set()
        if maintenance_service is not None:
            maintenance_service.begin_shutdown()
            maintenance_service.wait_until_idle()
        backend.stop()
        if window is not None:
            try:
                window.destroy()
            except Exception:  # noqa: BLE001
                pass
        guard.release()


def main(argv: list[str] | None = None) -> int:
    if getattr(sys, "frozen", False):
        multiprocessing.freeze_support()
    args = parse_args(argv)
    if args.version:
        print(f"Hephaestus {__version__}")
        return 0
    if args.check_runtime is not None:
        return run_check_runtime(args.check_runtime or None)
    if args.self_test is not None:
        return run_self_test(args)
    if args.headless:
        return run_headless(args)
    return run_window(args)


if __name__ == "__main__":
    sys.exit(main())
