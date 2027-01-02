"""Loopback tests for the Relay's live serving path in taskbridge.py.

The Relay binds a real TCP listener on 127.0.0.1 and answers real HTTP
requests, so these tests exercise `__aenter__` / `__aexit__`, `_handle`,
`_route`, and `_mcp` end to end instead of calling them with fakes.
Everything stays on loopback: no evaluator, model, or external network is
involved. Run with:

    python -m pytest tests/ -q
"""

import asyncio
import base64
import json
import socket

import pytest
from websockets.asyncio.client import connect as _ws_connect

import taskbridge
from taskbridge import TaskError


class _RelayStubSession(taskbridge.Session):
    """A Session whose container calls are canned and recorded.

    The real Session validates arguments and talks to the evaluator over a
    websocket; this stub answers from canned values so the Relay's own
    routing, framing, and error mapping are what the tests observe.
    """

    def __init__(self, mcp_servers=None):
        self.mcp_servers = list(mcp_servers or [])
        self.calls: list[tuple] = []
        self.exec_result = {
            "ok": True,
            "stdout": "hi\n",
            "stderr": "",
            "exit_code": 0,
        }
        self.read_result_value = {
            "ok": True,
            "content_b64": base64.b64encode(b"file\n").decode(),
            "size": 5,
        }
        self.http_reply = {
            "status": 200,
            "headers": {"Content-Type": "application/json"},
            "body": b"{}",
            "truncated": False,
        }
        self.fail_with: Exception | None = None

    async def exec(self, command, timeout_sec=120):
        self.calls.append(("exec", command, timeout_sec))
        if self.fail_with is not None:
            raise self.fail_with
        if not isinstance(command, str) or not command:
            raise TaskError("exec: command is required")
        return dict(self.exec_result)

    async def read_result(self, path):
        self.calls.append(("read_result", path))
        if self.fail_with is not None:
            raise self.fail_with
        if not isinstance(path, str) or not path:
            raise TaskError("read_file: path is required")
        return dict(self.read_result_value)

    async def write_file(self, path, data, append=False):
        self.calls.append(("write_file", path, data, append))
        if self.fail_with is not None:
            raise self.fail_with
        if not isinstance(path, str) or not path:
            raise TaskError("write_file: path is required")
        return len(data)

    async def http(self, url, method="POST", headers=None, body=b"", timeout_sec=120):
        self.calls.append(("http", url, method, headers, body))
        if self.fail_with is not None:
            raise self.fail_with
        return dict(self.http_reply)


def _serve(session, check):
    """Runs `check(relay, port)` with a live Relay for `session`."""

    async def main():
        async with taskbridge.Relay(session) as relay:
            port = relay._server.sockets[0].getsockname()[1]
            return await check(relay, port)

    return asyncio.run(main())


async def _raw_request(port, method, target, body=b"", headers=None):
    """Sends one raw HTTP request to `port`; returns (status, headers, body)."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    lines = [
        f"{method} {target} HTTP/1.1",
        "Host: 127.0.0.1",
        "Connection: close",
    ]
    if body:
        lines.append(f"Content-Length: {len(body)}")
    for key, value in (headers or {}).items():
        lines.append(f"{key}: {value}")
    writer.write(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    status_line, *header_lines = head.decode("latin-1").split("\r\n")
    status = int(status_line.split(" ", 2)[1])
    resp_headers = dict(line.split(": ", 1) for line in header_lines)
    return status, resp_headers, payload


# --- Relay lifecycle -----------------------------------------------------


def test_relay_url_embeds_a_random_token():
    async def check(relay, port):
        assert relay.url == f"http://127.0.0.1:{port}/{relay.token}"
        assert len(relay.token) == 32
        assert all(c in "0123456789abcdef" for c in relay.token)

    _serve(_RelayStubSession(), check)

    first = _RelayStubSession()
    second = _RelayStubSession()
    tokens = []

    async def collect(relay, port):
        tokens.append(relay.token)

    _serve(first, collect)
    _serve(second, collect)
    assert tokens[0] != tokens[1]


def test_relay_stops_listening_after_exit():
    async def main():
        async with taskbridge.Relay(_RelayStubSession()) as relay:
            port = relay._server.sockets[0].getsockname()[1]
        with pytest.raises(ConnectionRefusedError):
            await asyncio.open_connection("127.0.0.1", port)

    asyncio.run(main())


# --- exec / read_file / write_file happy paths ----------------------------


def test_relay_exec_happy_path():
    session = _RelayStubSession()
    session.exec_result = {
        "ok": True,
        "stdout": "hi\n",
        "stderr": "",
        "exit_code": 0,
        "type": "result",
        "id": "7",
    }

    async def check(relay, port):
        body = json.dumps({"command": "echo hi", "timeout_sec": 5}).encode()
        status, headers, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", body
        )
        assert status == 200
        assert headers["Content-Type"] == "application/json"
        result = json.loads(payload)
        assert result == {
            "ok": True,
            "stdout": "hi\n",
            "stderr": "",
            "exit_code": 0,
        }
        # _route strips the protocol's type/id keys from the result.
        assert "type" not in result and "id" not in result
        assert session.calls == [("exec", "echo hi", 5)]
        # The relay answers one request per connection and stays up.
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", body
        )
        assert status == 200
        assert json.loads(payload)["ok"] is True

    _serve(session, check)


def test_relay_exec_uses_default_timeout():
    session = _RelayStubSession()

    async def check(relay, port):
        status, _, _ = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b'{"command": "echo hi"}'
        )
        assert status == 200
        assert session.calls == [("exec", "echo hi", 120)]

    _serve(session, check)


def test_relay_read_file_happy_path():
    session = _RelayStubSession()

    async def check(relay, port):
        body = json.dumps({"path": "notes.txt"}).encode()
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/read_file", body
        )
        assert status == 200
        result = json.loads(payload)
        assert result["ok"] is True
        assert base64.b64decode(result["content_b64"]) == b"file\n"
        assert session.calls == [("read_result", "notes.txt")]

    _serve(session, check)


def test_relay_write_file_happy_path():
    session = _RelayStubSession()

    async def check(relay, port):
        body = json.dumps(
            {
                "path": "out.txt",
                "content_b64": base64.b64encode(b"hello").decode(),
                "append": True,
            }
        ).encode()
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/write_file", body
        )
        assert status == 200
        assert json.loads(payload) == {"ok": True, "size": 5}
        assert session.calls == [("write_file", "out.txt", b"hello", True)]
        # "" writes an empty file, without append.
        body = json.dumps({"path": "empty.txt", "content_b64": ""}).encode()
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/write_file", body
        )
        assert status == 200
        assert json.loads(payload) == {"ok": True, "size": 0}
        assert session.calls[-1] == ("write_file", "empty.txt", b"", False)

    _serve(session, check)


# --- _route rejections ----------------------------------------------------


def test_relay_wrong_token_is_404():
    session = _RelayStubSession()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", "/deadbeef/exec", b'{"command": "echo hi"}'
        )
        assert status == 404
        assert payload == b""
        assert session.calls == []

    _serve(session, check)


def test_relay_non_post_and_unknown_route_are_404():
    session = _RelayStubSession()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "GET", f"/{relay.token}/exec"
        )
        assert status == 404
        assert payload == b""
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/nope", b"{}"
        )
        assert status == 404
        assert payload == b""
        assert session.calls == []

    _serve(session, check)


def test_relay_non_json_and_non_object_bodies_are_400():
    session = _RelayStubSession()

    async def check(relay, port):
        status, headers, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b"{not json"
        )
        assert status == 400
        assert headers["Content-Type"] == "application/json"
        assert json.loads(payload) == {"error": "the body is a JSON object"}
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b"[1, 2]"
        )
        assert status == 400
        assert json.loads(payload) == {"error": "the body is a JSON object"}
        assert session.calls == []

    _serve(session, check)


def test_relay_refused_call_returns_ok_false_not_an_error_status():
    # A request the Session refuses never reaches the evaluator as a
    # malformed frame: the relay answers 200 with ok false.
    session = _RelayStubSession()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b"{}"
        )
        assert status == 200
        result = json.loads(payload)
        assert result["ok"] is False
        assert "command is required" in result["error"]
        session.fail_with = TaskError("evaluator said no")
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/read_file", b'{"path": "x"}'
        )
        assert status == 200
        assert json.loads(payload) == {"ok": False, "error": "evaluator said no"}

    _serve(session, check)


def test_relay_write_file_rejects_missing_and_bad_base64():
    session = _RelayStubSession()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/write_file", b'{"path": "x"}'
        )
        assert status == 200
        result = json.loads(payload)
        assert result["ok"] is False
        assert "content_b64 is required" in result["error"]
        body = json.dumps({"path": "x", "content_b64": "!!!"}).encode()
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/write_file", body
        )
        assert status == 200
        result = json.loads(payload)
        assert result["ok"] is False
        assert "not base64 text" in result["error"]
        assert session.calls == []

    _serve(session, check)



# --- _mcp proxy ------------------------------------------------------------


def _mcp_session():
    return _RelayStubSession(
        mcp_servers=[{"name": "tools", "url": "https://mcp.example.com/sse"}]
    )


def test_relay_mcp_unknown_server_is_404():
    session = _mcp_session()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/mcp/nope/", b"{}"
        )
        assert status == 404
        assert payload == b"no such MCP server"
        assert session.calls == []

    _serve(session, check)


def test_relay_mcp_get_and_unknown_method_are_405():
    session = _mcp_session()

    async def check(relay, port):
        status, headers, payload = await _raw_request(
            port, "GET", f"/{relay.token}/mcp/tools/"
        )
        assert status == 405
        assert payload == b""
        assert "GET" not in headers["Allow"]
        assert "POST" in headers["Allow"]
        status, _, _ = await _raw_request(
            port, "BREW", f"/{relay.token}/mcp/tools/", b"{}"
        )
        assert status == 405
        assert session.calls == []

    _serve(session, check)


def test_relay_mcp_oversize_body_is_413(monkeypatch):
    monkeypatch.setattr(taskbridge, "MAX_HTTP_BYTES", 10)
    session = _mcp_session()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/mcp/tools/", b"0123456789x"
        )
        assert status == 413
        assert json.loads(payload) == {
            "error": "the body is over the 10 bytes an http request carries"
        }
        assert session.calls == []

    _serve(session, check)


def test_relay_mcp_refused_and_truncated_replies():
    session = _mcp_session()

    async def check(relay, port):
        session.fail_with = TaskError("path outside the server")
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/mcp/tools/", b"{}"
        )
        assert status == 400
        assert json.loads(payload) == {"error": "path outside the server"}
        session.fail_with = None
        session.http_reply = {
            "status": 200,
            "headers": {},
            "body": b"",
            "truncated": True,
        }
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/mcp/tools/", b"{}"
        )
        assert status == 502
        assert (
            payload
            == b"the MCP server's response is larger than the protocol carries"
        )

    _serve(session, check)


def test_relay_mcp_happy_path_forwards_and_filters():
    session = _mcp_session()
    session.http_reply = {
        "status": 202,
        "headers": {
            "Content-Type": "application/json",
            "Mcp-Session-Id": "s-1",
            "X-Dropped": "nope",
        },
        "body": b'{"jsonrpc": "2.0"}',
        "truncated": False,
    }

    async def check(relay, port):
        status, headers, payload = await _raw_request(
            port,
            "POST",
            f"/{relay.token}/mcp/tools/extra?x=1",
            b'{"jsonrpc": "2.0"}',
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer t",
                "X-Custom": "drop me",
            },
        )
        assert status == 202
        assert payload == b'{"jsonrpc": "2.0"}'
        # Only the protocol headers come back.
        assert headers["Content-Type"] == "application/json"
        assert headers["Mcp-Session-Id"] == "s-1"
        assert "X-Dropped" not in headers
        # The destination URL, method, kept headers, and body go on.
        assert session.calls == [
            (
                "http",
                "https://mcp.example.com/sse/extra?x=1",
                "POST",
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer t",
                },
                b'{"jsonrpc": "2.0"}',
            )
        ]

    _serve(session, check)


def test_relay_mcp_url_quoted_server_name_matches():
    session = _RelayStubSession(
        mcp_servers=[{"name": "my tools", "url": "https://mcp.example.com/sse"}]
    )

    async def check(relay, port):
        status, _, _ = await _raw_request(
            port, "POST", f"/{relay.token}/mcp/my%20tools/", b"{}"
        )
        assert status == 200
        assert session.calls[0][0] == "http"

    _serve(session, check)


# --- serve_forever / run ---------------------------------------------------


def _free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def test_serve_forever_serves_a_task_over_websocket():
    async def main():
        async def handler(session):
            return "done!"

        port = _free_port()
        server = asyncio.create_task(taskbridge.serve_forever(handler, port))
        await _wait_listening(port)
        async with _ws_connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"type": "task", "instruction": "hi"}))
            reply = json.loads(await ws.recv())
            assert reply == {"type": "done", "final_message": "done!"}
        server.cancel()
        with pytest.raises(asyncio.CancelledError):
            await server

    asyncio.run(main())


async def _wait_listening(port):
    """Waits until something accepts TCP on `port` (the server's listen)."""
    for _ in range(100):
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()
            await writer.wait_closed()
            return
        except ConnectionRefusedError:
            await asyncio.sleep(0.05)
    raise AssertionError("serve_forever never started listening")


def test_serve_forever_serves_a_second_task():
    """The "indefinitely" in serve_forever's docstring: a second
    connection after a clean first task gets its own answer."""
    async def main():
        async def handler(session):
            return f"done: {session.instruction}"

        port = _free_port()
        server = asyncio.create_task(taskbridge.serve_forever(handler, port))
        await _wait_listening(port)
        async with _ws_connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"type": "task", "instruction": "one"}))
            reply = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert reply == {"type": "done", "final_message": "done: one"}
        async with _ws_connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"type": "task", "instruction": "two"}))
            reply = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert reply == {"type": "done", "final_message": "done: two"}
        server.cancel()
        with pytest.raises(asyncio.CancelledError):
            await server

    asyncio.run(main())


def test_serve_forever_survives_a_client_disconnecting_mid_task():
    """A client that vanishes mid-task must not take the server down:
    the next connection still gets its answer."""
    async def main():
        async def handler(session):
            if session.instruction == "slow":
                await asyncio.sleep(5)
            return f"done: {session.instruction}"

        port = _free_port()
        server = asyncio.create_task(taskbridge.serve_forever(handler, port))
        await _wait_listening(port)
        ws = await _ws_connect(f"ws://127.0.0.1:{port}")
        await ws.send(json.dumps({"type": "task", "instruction": "slow"}))
        await asyncio.sleep(0.5)
        await ws.close()
        await asyncio.sleep(0.5)
        async with _ws_connect(f"ws://127.0.0.1:{port}") as ws:
            await ws.send(json.dumps({"type": "task", "instruction": "four"}))
            reply = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert reply == {"type": "done", "final_message": "done: four"}
        server.cancel()
        with pytest.raises(asyncio.CancelledError):
            await server

    asyncio.run(main())


def test_run_swallows_keyboard_interrupt(monkeypatch):
    seen = []

    def fake_run(coro):
        seen.append(coro)
        coro.close()
        raise KeyboardInterrupt

    monkeypatch.setattr(asyncio, "run", fake_run)
    assert taskbridge.run(lambda session: "x", port=8765) is None
    assert len(seen) == 1
    assert seen[0].cr_code.co_name == "serve_forever"


# --- MCPClient.call_tool ---------------------------------------------------


def test_mcp_call_tool_returns_the_rpc_result():
    seen: dict = {}

    class _HttpOnlySession:
        async def http(self, url, method, headers, body, timeout_sec=120):
            request = json.loads(body)
            seen["request"] = request
            reply_body = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": request["id"],
                    "result": {"content": [{"type": "text", "text": "ok"}]},
                }
            ).encode()
            return {
                "status": 200,
                "headers": {},
                "body": reply_body,
                "truncated": False,
            }

    client = taskbridge.MCPClient(
        _HttpOnlySession(), "https://mcp.example.com/sse"
    )
    result = asyncio.run(client.call_tool("greet", {"name": "world"}))
    assert result == {"content": [{"type": "text", "text": "ok"}]}
    assert seen["request"]["method"] == "tools/call"
    assert seen["request"]["params"] == {
        "name": "greet",
        "arguments": {"name": "world"},
    }


# --- _handle error mapping -------------------------------------------------


def test_relay_malformed_request_line_is_400_and_relay_survives():
    session = _RelayStubSession()

    async def check(relay, port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"GARBAGE\r\n\r\n")
        await writer.drain()
        raw = await reader.read()
        writer.close()
        head, _, payload = raw.partition(b"\r\n\r\n")
        assert head.decode("latin-1").split(" ", 2)[1] == "400"
        assert json.loads(payload) == {"error": "not an HTTP/1.x request line"}
        # One bad request never stops the relay.
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b'{"command": "echo hi"}'
        )
        assert status == 200
        assert json.loads(payload)["ok"] is True

    _serve(session, check)


def test_relay_request_ending_mid_body_is_400():
    session = _RelayStubSession()

    async def check(relay, port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(
            b"POST /x HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 10\r\n\r\nab"
        )
        await writer.drain()
        writer.write_eof()
        raw = await reader.read()
        writer.close()
        head, _, payload = raw.partition(b"\r\n\r\n")
        assert head.decode("latin-1").split(" ", 2)[1] == "400"
        assert json.loads(payload) == {
            "error": "the request ended before its body did"
        }
        assert session.calls == []

    _serve(session, check)


def test_relay_unexpected_container_error_is_500_and_relay_survives():
    session = _RelayStubSession()
    session.fail_with = RuntimeError("boom")

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b'{"command": "echo hi"}'
        )
        assert status == 500
        assert json.loads(payload) == {"error": "RuntimeError: boom"}
        session.fail_with = None
        status, _, _ = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b'{"command": "echo hi"}'
        )
        assert status == 200

    _serve(session, check)


def test_relay_session_cancelled_mid_request_answers_503():
    # `Cancelled` here is the harness's own exception, raised when the
    # session is cancelled while a container call is in flight — not
    # asyncio task cancellation, which still propagates out of _handle.
    session = _RelayStubSession()
    session.fail_with = taskbridge.Cancelled()

    async def check(relay, port):
        status, _, payload = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b'{"command": "echo hi"}'
        )
        assert status == 503
        assert json.loads(payload) == {"error": "cancelled"}
        session.fail_with = None
        status, _, _ = await _raw_request(
            port, "POST", f"/{relay.token}/exec", b'{"command": "echo hi"}'
        )
        assert status == 200

    _serve(session, check)
