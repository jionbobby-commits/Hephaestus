"""Packaged V2 AI acceptance: real dist EXE + loopback Mock Ollama.

This harness starts the built desktop EXE in --headless mode with a known
per-launch capability token, points an Ollama provider at a local mock, and
exercises the same HTTP/SSE contracts the Windows UI uses. It never contacts a
paid API and never touches the real user database.
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
EXE = Path(
    os.environ.get(
        "HEPHAESTUS_TEST_EXE",
        str(ROOT / "dist" / "Hephaestus" / "Hephaestus.exe"),
    )
)
TOKEN = "v2-packaged-ai-capability-0123456789abcdef0123456789abcdef"
CAP = {"X-Hephaestus-Capability": TOKEN, "X-Hephaestus-Platform": "desktop"}
NORMAL_MARK = "PACKAGED_NORMAL_OK"
REGEN_MARK = "PACKAGED_REGEN_OK"
STOP_MARK = "STOP_PACKAGED"
FULL_STOP_MARK = "SHOULD_NOT_APPEAR"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class MockOllama:
    def __init__(self, port: int) -> None:
        self.port = port
        self.requests: list[dict[str, Any]] = []
        self.mode: str | None = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _json(self, status: int, payload: Any) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path.split("?")[0] == "/api/tags":
                    self._json(200, {"models": [{"name": "mock-1", "model": "mock-1", "size": 1234}]})
                else:
                    self._json(404, {"error": "not found"})

            def do_POST(self) -> None:
                if self.path.split("?")[0] != "/api/chat":
                    self._json(404, {"error": "not found"})
                    return
                length = int(self.headers.get("Content-Length") or 0)
                try:
                    payload = json.loads(self.rfile.read(length) or b"{}")
                except Exception:
                    payload = {}
                outer.requests.append(payload)
                messages = payload.get("messages") if isinstance(payload, dict) else []
                last_user = ""
                for item in reversed(messages or []):
                    if isinstance(item, dict) and item.get("role") == "user":
                        last_user = str(item.get("content") or "")
                        break
                if STOP_MARK in last_user:
                    text = (STOP_MARK + "第一段。第二段。第三段。") * 40 + FULL_STOP_MARK
                    chunks = [text[i:i + 12] for i in range(0, len(text), 12)]
                    delay = 0.14
                elif outer.mode == "regen" or "REGEN" in last_user:
                    text = REGEN_MARK + "：**重新生成**成功。"
                    chunks = [text[i:i + 16] for i in range(0, len(text), 16)]
                    delay = 0.04
                else:
                    text = (
                        NORMAL_MARK + chr(10) + chr(10)
                        + "**打包验收**：流式、Markdown、代码块。" + chr(10) + chr(10)
                        + chr(96) * 3 + "python" + chr(10)
                        + "print('hello packaged mock')" + chr(10) + chr(96) * 3 + chr(10)
                    )
                    chunks = [text[i:i + 16] for i in range(0, len(text), 16)]
                    delay = 0.04
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    for chunk in chunks:
                        line = json.dumps({"model": "mock-1", "message": {"role": "assistant", "content": chunk}, "done": False}, ensure_ascii=False)
                        self.wfile.write((line + chr(10)).encode("utf-8"))
                        self.wfile.flush()
                        time.sleep(delay)
                    done = json.dumps({"model": "mock-1", "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 20, "eval_count": 30})
                    self.wfile.write((done + chr(10)).encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def parse_sse(response: httpx.Response) -> list[dict[str, Any]]:
    events = []
    for line in response.iter_lines():
        if line.startswith("data: "):
            try:
                events.append(json.loads(line[6:]))
            except json.JSONDecodeError:
                events.append({"type": "parse_error", "raw": line})
    return events


def send_stream(client: httpx.Client, conversation_id: str, content: str) -> list[dict[str, Any]]:
    with client.stream(
        "POST",
        f"/api/v2/ai/conversations/{conversation_id}/messages",
        json={"content": content, "stream": True},
        headers={**CAP, "Accept": "text/event-stream"},
        timeout=30.0,
    ) as response:
        assert response.status_code == 200, response.read().decode("utf-8", "replace")[:500]
        return parse_sse(response)


def main() -> int:
    if not EXE.exists():
        print("SKIP: dist/Hephaestus/Hephaestus.exe is missing")
        return 0
    checks: list[dict[str, Any]] = []
    notes: list[str] = []

    def check(name: str, ok: bool, detail: Any = None) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    report_dir = Path(tempfile.gettempdir()) / "heph_v2_package_ai"
    report_dir.mkdir(parents=True, exist_ok=True)
    data_dir = report_dir / "data"
    if data_dir.exists():
        import shutil
        shutil.rmtree(data_dir)
    data_dir.mkdir(parents=True)
    mock_port = free_port()
    mock = MockOllama(mock_port)
    mock.start()
    port = free_port()
    env = dict(os.environ)
    env["HEPHAESTUS_AI_TOKEN"] = TOKEN
    proc = subprocess.Popen(
        [str(EXE), "--headless", "--data-dir", str(data_dir), "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    )
    client: httpx.Client | None = None
    try:
        line = proc.stdout.readline() if proc.stdout else ""
        started = json.loads(line) if line.strip().startswith("{") else {}
        check("backend_started", bool(started.get("ok")), started)
        base = str(started.get("url") or f"http://127.0.0.1:{port}")
        client = httpx.Client(base_url=base, headers=CAP, timeout=10.0)
        deadline = time.time() + 20
        health = None
        while time.time() < deadline:
            try:
                health = client.get("/health")
                if health.status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        check("health", bool(health and health.status_code == 200), health.json() if health else None)
        status = client.get("/api/v2/status")
        check("v2_ready", status.status_code == 200 and status.json().get("data_mode") == "v2_ready", status.text[:300])
        missing = httpx.get(base + "/api/v2/ai/providers", timeout=5.0)
        check("missing_capability_401", missing.status_code == 401, missing.text[:200])

        created = client.post("/api/v2/ai/providers", json={
            "kind": "ollama", "label": "打包 Mock Ollama",
            "base_url": f"http://127.0.0.1:{mock_port}", "model": "mock-1",
            "params": {"temperature": 0.2, "max_tokens": 128, "timeout_seconds": 10},
        })
        provider = created.json() if created.status_code == 201 else {}
        check("provider_create", created.status_code == 201, created.text[:300])
        provider_id = provider.get("id")
        models = client.get(f"/api/v2/ai/providers/{provider_id}/models")
        model_names = [m.get("id") or m.get("name") for m in models.json().get("models", [])] if models.status_code == 200 else []
        check("models", models.status_code == 200 and "mock-1" in model_names, model_names)
        test = client.post(f"/api/v2/ai/providers/{provider_id}/test")
        check("provider_test", test.status_code == 200 and test.json().get("ok") is True, test.text[:300])

        conversation = client.post("/api/v2/ai/conversations", json={"provider_id": provider_id, "title": "打包验收对话"})
        conv = conversation.json() if conversation.status_code == 201 else {}
        check("conversation_create", conversation.status_code == 201, conversation.text[:300])
        conversation_id = conv.get("id")

        events = send_stream(client, conversation_id, "请流式回答")
        kinds = [e.get("type") for e in events]
        done = next((e for e in events if e.get("type") == "done"), {})
        content = done.get("reply", {}).get("assistant_message", {}).get("content", "")
        check("stream_sse", kinds[:1] == ["start"] and "delta" in kinds and kinds[-1:] == ["done"], kinds)
        check("stream_content", NORMAL_MARK in content and chr(96) * 3 + "python" in content, content[:200])
        assistant_id = done.get("reply", {}).get("assistant_message", {}).get("id")

        mock.mode = "regen"
        regen_events = []
        with client.stream(
            "POST",
            f"/api/v2/ai/conversations/{conversation_id}/messages/{assistant_id}/regenerate",
            json={"message_id": assistant_id, "stream": True},
            headers={**CAP, "Accept": "text/event-stream"},
            timeout=30.0,
        ) as response:
            check("regenerate_status", response.status_code == 200, response.status_code)
            regen_events = parse_sse(response)
        mock.mode = None
        regen_done = next((e for e in regen_events if e.get("type") == "done"), {})
        regen_text = regen_done.get("reply", {}).get("assistant_message", {}).get("content", "")
        check("regenerate_content", REGEN_MARK in regen_text and regen_done.get("reply", {}).get("assistant_message", {}).get("id") == assistant_id, regen_text[:200])

        stop_result: dict[str, Any] = {}
        stop_events: list[dict[str, Any]] = []
        first_delta = threading.Event()

        def consume_stop() -> None:
            with client.stream(
                "POST",
                f"/api/v2/ai/conversations/{conversation_id}/messages",
                json={"content": STOP_MARK + " 请生成长文本", "stream": True},
                headers={**CAP, "Accept": "text/event-stream"},
                timeout=30.0,
            ) as response:
                assert response.status_code == 200
                for line in response.iter_lines():
                    if line.startswith("data: "):
                        event = json.loads(line[6:])
                        stop_events.append(event)
                        if event.get("type") == "delta":
                            first_delta.set()

        worker = threading.Thread(target=consume_stop, daemon=True)
        worker.start()
        check("stop_delta_seen", first_delta.wait(10.0), None)
        stop_response = client.post(f"/api/v2/ai/conversations/{conversation_id}/stop", json={})
        if stop_response.status_code == 200:
            stop_result = stop_response.json()
        worker.join(15.0)
        joined = json.dumps(stop_events, ensure_ascii=False)
        check("stop_api", stop_response.status_code == 200 and stop_result.get("stopped") is True, stop_result)
        check("stop_terminal_event", any(e.get("type") == "stopped" for e in stop_events), [e.get("type") for e in stop_events][-5:])
        check("stop_no_tail", FULL_STOP_MARK not in joined, FULL_STOP_MARK in joined)

        messages = client.get(f"/api/v2/ai/conversations/{conversation_id}/messages").json()
        assistants = [m for m in messages.get("items", []) if m.get("role") == "assistant"]
        check("stop_persisted", assistants and assistants[-1].get("status") == "stopped" and FULL_STOP_MARK not in assistants[-1].get("content", ""), assistants[-1].get("status") if assistants else None)

        persona = client.patch("/api/v2/settings", json={
            "assistant_name": "锻造助手",
            "assistant_style": "professional",
            "response_length": "short",
            "assistant_custom_prompt": "回答先给结论。",
        })
        check("persona_save", persona.status_code == 200 and persona.json().get("assistant_name") == "锻造助手", persona.text[:300])
        persona_conv = client.post("/api/v2/ai/conversations", json={"provider_id": provider_id, "title": "人格注入对话"}).json()
        persona_events = send_stream(client, persona_conv["id"], "人格注入检查")
        persona_done = next((e for e in persona_events if e.get("type") == "done"), {})
        check("persona_stream", bool(persona_done), [e.get("type") for e in persona_events])
        system_text = ""
        for payload in reversed(mock.requests):
            for message in payload.get("messages", []):
                if message.get("role") == "system":
                    system_text = message.get("content", "")
                    break
            if system_text:
                break
        check("persona_injected", "锻造助手" in system_text and "安全规则" in system_text and "回答先给结论" in system_text, system_text[:200])

        online = client.post("/api/v2/ai/providers", json={
            "kind": "openai", "label": "打包在线校验", "base_url": "http://127.0.0.1:9/v1",
            "model": "gpt-test", "api_key": "sk-test-packaged-only-0123456789",
        })
        online_body = online.text
        online_id = online.json().get("id") if online.status_code == 201 else None
        check("online_secret_not_returned", online.status_code == 201 and "sk-test" not in online_body and "api_key" not in online_body, online_body[:300])
        listing = client.get("/api/v2/ai/providers").text
        check("provider_list_no_secret", "sk-test" not in listing, listing[:300])
        if online_id:
            client.delete(f"/api/v2/ai/providers/{online_id}")

        unauthorized = httpx.post(base + f"/api/v2/ai/conversations/{conversation_id}/stop", json={}, timeout=5.0)
        check("stop_requires_capability", unauthorized.status_code == 401, unauthorized.text[:200])

        conv_before = client.get(f"/api/v2/ai/conversations/{conversation_id}").json()
        check("conversation_detail", conv_before.get("conversation", {}).get("id") == conversation_id and conv_before.get("total", 0) >= 3, conv_before.get("total"))
    finally:
        if client is not None:
            client.close()
        try:
            if proc.stdin is not None:
                proc.stdin.write("stop\n")
                proc.stdin.flush()
        except OSError:
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        mock.stop()

    db_path = data_dir / "hephaestus.db"
    try:
        conn = sqlite3.connect("file:" + db_path.as_posix() + "?mode=ro", uri=True)
        tables = [row[0] for row in conn.execute("select name from sqlite_master where type='table'")]
        conv_count = conn.execute("select count(*) from v2_conversations").fetchone()[0]
        msg_count = conn.execute("select count(*) from v2_messages").fetchone()[0]
        settings_row = conn.execute("select value_json from v2_settings where key='assistant_name'").fetchone()
        settings = (json.loads(settings_row[0]),) if settings_row else None
        integrity = conn.execute("pragma integrity_check").fetchone()[0]
        conn.close()
        check("db_v2_tables", "v2_conversations" in tables and "v2_schema_migrations" in tables, tables)
        check("db_persisted", conv_count >= 2 and msg_count >= 4, {"conversations": conv_count, "messages": msg_count})
        check("db_persona", bool(settings and settings[0] == "锻造助手"), settings)
        check("db_integrity", integrity == "ok", integrity)
    except Exception as exc:
        check("db_inspect", False, repr(exc))

    failures = [c for c in checks if not c["ok"]]
    report = {
        "exe": str(EXE),
        "checks": checks,
        "passed": len(checks) - len(failures),
        "failed": len(failures),
        "failures": failures,
    }
    out = report_dir / "packaged_ai_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in checks:
        print(("PASS " if item["ok"] else "FAIL ") + item["name"])
    print(json.dumps({"passed": report["passed"], "failed": report["failed"], "report": str(out)}, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
