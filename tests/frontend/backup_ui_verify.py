"""Real WebView2 verification for the V2.0.2 backup UI.

Uses a temporary SQLite database and a hidden pywebview window.  It never
touches %LOCALAPPDATA%\\Hephaestus.

Run:
  .venv\\Scripts\\python.exe tests/frontend/backup_ui_verify.py --root <empty-temp-dir>
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tests.frontend.ui_verify import api, start_server, stop_server  # noqa: E402


def run_ui(url: str, root: Path) -> dict[str, Any]:
    import webview

    window = webview.create_window(
        "Hephaestus backup UI verification",
        url + "/?desktop=1",
        width=1280,
        height=900,
        hidden=True,
    )
    result: dict[str, Any] = {"steps": [], "ui": {}, "http": {}}

    def js(script: str) -> Any:
        return window.evaluate_js(script)

    def step(name: str, value: Any = None) -> None:
        result["steps"].append({"name": name, "at": round(time.time(), 3), "value": value})

    def wait_for(expression: str, timeout: float = 45.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if js(f"Boolean({expression})") is True:
                    return True
            except Exception:
                pass
            time.sleep(0.2)
        return False

    def snapshot() -> dict[str, Any]:
        raw = js("""JSON.stringify({
          ready: !!(window.HephaestusStore && HephaestusStore.status),
          label: window.HephaestusStore ? HephaestusStore.label : null,
          notes: window.HephaestusStore ? HephaestusStore.data.notes.map(n => n.title || '') : [],
          modal: (() => { const ms = [...document.querySelectorAll('.modal-back:not([hidden]) .modal')]; return ms.length ? ms[ms.length - 1].innerText : null; })(),
          status: document.querySelector('#backupStatus') ? document.querySelector('#backupStatus').textContent : null,
          items: [...document.querySelectorAll('.backup-item')].map(x => x.innerText),
          restore: (() => { const b = document.querySelector("[data-bk='restore']"); return b ? {disabled: b.disabled, name: b.dataset.name, html: b.outerHTML} : null; })(),
          restoreButtons: document.querySelectorAll("[data-bk='restore']").length,
        })""")
        return json.loads(raw)

    def record(name: str) -> dict[str, Any]:
        snap = snapshot()
        result["ui"][name] = snap
        step(name, {"notes": snap["notes"], "modal": bool(snap["modal"]), "status": snap["status"]})
        return snap

    def click(selector: str) -> bool:
        return bool(js(f"""(() => {{ const el = document.querySelector({json.dumps(selector)}); if (!el) return false; el.click(); return true; }})()"""))

    def click_text(selector: str, text: str) -> bool:
        return bool(js(f"""(() => {{
          const el = [...document.querySelectorAll({json.dumps(selector)})].find(x => x.textContent.trim() === {json.dumps(text)});
          if (!el) return false; el.click(); return true;
        }})()"""))

    def set_input(selector: str, value: str) -> bool:
        return bool(js(f"""(() => {{
          const el = document.querySelector({json.dumps(selector)}); if (!el) return false;
          el.value = {json.dumps(value)}; el.dispatchEvent(new Event('input', {{bubbles:true}})); return true;
        }})()"""))

    def driver() -> None:
        try:
            if not wait_for("document.readyState === 'complete' && window.HephaestusStore && HephaestusStore.status", 60):
                result["error"] = "UI did not initialize"
                return
            time.sleep(0.8)
            record("initial")

            if not click("#moreBtn"):
                result["error"] = "more button missing"
                return
            if not wait_for("[...document.querySelectorAll('.menu button')].some(b => b.textContent.includes('备份与恢复'))", 5):
                result["error"] = "backup menu missing"
                return
            click_text(".menu button", "备份与恢复")
            if not wait_for("(() => { const m = document.querySelector('.modal-back:not([hidden]) .modal'); return !!m && m.innerText.includes('创建备份'); })()", 15):
                result["error"] = "backup modal did not open"
                return
            record("modal_opened")

            click("[data-bk='create']")
            if not wait_for("document.querySelectorAll('.backup-item').length > 0", 30):
                result["error"] = "backup was not listed"
                return
            time.sleep(0.6)
            created = record("after_create")
            result["backup_items"] = len(created["items"])

            click("[data-bk='verify']")
            if not wait_for("(() => { const s = document.querySelector('#backupStatus'); return !!s && s.textContent.includes('校验通过'); })()", 20):
                result["error"] = "verify status missing"
                return
            record("after_verify")

            status, created_after = api(url, "/api/v2/notes", "POST", {"title": "UI 恢复后应消失", "content_html": "<p>temporary</p>"})
            step("server_note_after_backup", status)
            result["http"]["note_after_backup"] = created_after

            result["restore_click"] = click("[data-bk='restore']")
            time.sleep(0.8)
            record("after_restore_click")
            if not wait_for("(() => { const ms = [...document.querySelectorAll('.modal-back:not([hidden]) .modal')]; return ms.length > 0 && ms[ms.length - 1].innerText.includes('恢复备份'); })()", 10):
                result["error"] = "first restore confirmation missing"
                return
            click_text(".modal-back:not([hidden]) .modal footer button", "继续")
            if not wait_for("(() => { const ms = [...document.querySelectorAll('.modal-back:not([hidden]) .modal')]; return ms.length > 0 && ms[ms.length - 1].innerText.includes('再次确认恢复'); })()", 10):
                result["error"] = "restore word confirmation missing"
                return
            if not set_input("#backupConfirmInput", "RESTORE"):
                result["error"] = "restore confirmation input missing"
                return
            click_text(".modal-back:not([hidden]) .modal footer button", "确认恢复")
            if not wait_for("(() => { const s = document.querySelector('#backupStatus'); return !!s && s.textContent.includes('恢复成功'); })()", 30):
                result["error"] = "restore success status missing"
                return
            record("after_restore_status")

            # The page reloads after 1.2 s; wait for the restored snapshot.
            time.sleep(3.0)
            wait_for("document.readyState === 'complete' && window.HephaestusStore && HephaestusStore.status", 60)
            time.sleep(0.8)
            restored = record("after_reload")
            result["restored_titles"] = restored["notes"]
        except Exception as exc:
            result["error"] = repr(exc)
        finally:
            try:
                window.destroy()
            except Exception:
                pass

    webview.start(driver, gui="edgechromium", debug=False, private_mode=False)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None)
    args = parser.parse_args()
    root = Path(args.root) if args.root else Path(tempfile.mkdtemp(prefix="heph-backup-ui-"))
    root.mkdir(parents=True, exist_ok=True)
    db = root / "hephaestus.db"
    log = root / "server.log"
    os.environ["HEPHAESTUS_DESKTOP"] = "1"
    proc, url = start_server(db, log)
    try:
        # Seed one note before the UI loads so the backup contains known data.
        api(url, "/api/v2/notes", "POST", {"title": "UI 快照保留", "content_html": "<p>keep</p>"})
        result = run_ui(url, root)
    finally:
        stop_server(proc)
    result["root"] = str(root)
    result["db"] = str(db)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result.get("error") else 1


if __name__ == "__main__":
    raise SystemExit(main())
