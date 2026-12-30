"""Offline tests for the NorGamer publishing tool; no test creates a live submission."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import urllib.error

import pytest

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "skills" / "publish2norgamer" / "scripts" / "publish_to_norgamer.py"
spec = importlib.util.spec_from_file_location("publish_to_norgamer_under_test", SCRIPT)
pub = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pub)

BASE = [
    "--url", "https://my-user.github.io/my-game/",
    "--title", "Moon Fox",
    "--description", "Guide a little fox through a moonlit forest.",
]


class Response(io.BytesIO):
    def __init__(self, code, data):
        super().__init__(data if isinstance(data, bytes) else json.dumps(data).encode())
        self.code = code
        self.status = code


def mock_http(monkeypatch, code=201, data=None, error=None):
    calls = []

    class Opener:
        def open(self, req, timeout):
            calls.append(req)
            if error:
                raise error
            if code >= 400:
                raise urllib.error.HTTPError(req.full_url, code, "error", {}, io.BytesIO(json.dumps(data).encode()))
            return Response(code, data)

    monkeypatch.setattr(pub.urllib.request, "build_opener", lambda *args: Opener())
    return calls


def test_dry_run_is_offline(monkeypatch, capsys, tmp_path):
    calls = mock_http(monkeypatch)
    game = tmp_path / "game.html"
    game.write_text("<!DOCTYPE html><html><body><canvas></canvas></body></html>", encoding="utf-8")
    code = pub.main(BASE + ["--author", "@fox", "--author-url", "https://github.com/fox",
                            "--tags", "platformer, pixel art", "--made-with-asf",
                            "--file", str(game), "--dry-run", "--json"])
    assert code == 0
    assert not calls
    out = json.loads(capsys.readouterr().out)
    assert out["endpoint"] == "https://norgamer.com/api/submit"
    assert out["payload"] == {
        "name": "Moon Fox",
        "play_url": "https://my-user.github.io/my-game/",
        "description": "Guide a little fox through a moonlit forest.",
        "author": "@fox",
        "author_url": "https://github.com/fox",
        "tags": ["platformer", "pixel art", pub.ASF_TAG],
    }


@pytest.mark.parametrize("url", [
    "http://example.org/game", "file:///tmp/game.html", "./game.html",
    "https://localhost/game", "https://127.0.0.1/", "https://192.168.1.2/",
    "https://[::1]/", "https://game.local/", "https://user:pass@example.org/",
    "https://example.org:bad/", "https://example.org/a b", "https:///missing",
])
def test_rejects_invalid_urls(monkeypatch, url):
    calls = mock_http(monkeypatch)
    assert pub.main(["--url", url, *BASE[2:]]) == 2
    assert not calls


@pytest.mark.parametrize("extra", [
    ["--title", "x"],
    ["--description", "short"],
    ["--description", "x" * 301],
    ["--author", "x" * 81],
    ["--tags", "a,b,c,d,e", "--made-with-asf"],
    ["--tags", "x" * 33],
    ["--source-url", "http://example.org"],
    ["--file", "/nonexistent/game.html"],
])
def test_rejects_invalid_fields(monkeypatch, extra):
    calls = mock_http(monkeypatch)
    assert pub.main(BASE + extra + ["--dry-run"]) == 2
    assert not calls


def test_submit_success(monkeypatch, capsys):
    calls = mock_http(monkeypatch, 201, {
        "ok": True, "submission_id": "ng_sub_0123456789abcdef", "status": "queued",
        "status_url": "https://norgamer.com/api/submit/ng_sub_0123456789abcdef",
    })
    assert pub.main(["--title", "月光狐狸", *BASE[:2], *BASE[4:]]) == 0
    assert len(calls) == 1
    req = calls[0]
    assert req.full_url == pub.SUBMIT_URL and req.get_method() == "POST"
    assert req.get_header("User-agent") == pub.USER_AGENT
    assert req.get_header("Authorization") is None
    assert json.loads(req.data)["name"] == "月光狐狸"
    out = capsys.readouterr().out
    assert "https://norgamer.com/api/submit/ng_sub_0123456789abcdef" in out


@pytest.mark.parametrize("code,data,expected", [
    (409, {"ok": False, "error": "already_listed", "listed_url": "https://norgamer.com/game/moon-fox"}, 3),
    (422, {"ok": False, "error": "unreachable", "message": "Not reachable"}, 1),
    (429, {"ok": False, "error": "rate_limited", "message": "Too many"}, 1),
    (200, {"ok": True, "status": "queued"}, 1),
])
def test_submit_errors(monkeypatch, capsys, code, data, expected):
    calls = mock_http(monkeypatch, code, data)
    assert pub.main(BASE) == expected
    assert len(calls) == 1
    assert "Error" in capsys.readouterr().err


def test_timeout_does_not_retry(monkeypatch, capsys):
    calls = mock_http(monkeypatch, error=TimeoutError("timed out"))
    assert pub.main(BASE) == 1
    assert len(calls) == 1
    assert "--check-url" in capsys.readouterr().err


def test_status_and_check_url(monkeypatch, capsys):
    calls = mock_http(monkeypatch, 200, {
        "ok": True, "status": "listed", "listed_url": "https://norgamer.com/game/moon-fox",
    })
    assert pub.main(["--status", "ng_sub_0123456789abcdef"]) == 0
    assert calls[-1].get_method() == "GET"
    assert "https://norgamer.com/game/moon-fox" in capsys.readouterr().out

    calls = mock_http(monkeypatch, 200, {
        "jsonrpc": "2.0", "id": 1,
        "result": {"structuredContent": {"ok": True, "status": "not_found"}},
    })
    assert pub.main(["--check-url", "https://my-user.github.io/my-game/", "--json"]) == 0
    assert json.loads(calls[-1].data)["params"]["name"] == "check_submission"
    assert json.loads(capsys.readouterr().out)["status"] == "not_found"


def test_repository_entry_point(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "publish_to_norgamer.py"), *BASE, "--dry-run", "--json"],
        cwd=tmp_path, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["dry_run"] is True
