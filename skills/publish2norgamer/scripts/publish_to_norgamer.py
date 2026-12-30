#!/usr/bin/env python3
"""Submit a publicly hosted browser game to NorGamer. Python 3.10+, standard library only.

NorGamer does not host uploaded files: --url must be a live public HTTPS play link.
No NorGamer account or API key is needed.

Exit codes: 0 success (including dry run), 1 request or server error, 2 invalid input,
3 duplicate submission or already listed game.
"""
from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

SITE = "https://norgamer.com"
SUBMIT_URL = SITE + "/api/submit"
MCP_URL = SITE + "/mcp"
ASF_TAG = "Made with Agent Sprite Forge"
USER_AGENT = "AgentSpriteForge-publish2norgamer/1.0"
TIMEOUT = 60


class ValidationError(ValueError):
    pass


class RequestError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def length(value: str) -> int:
    """Match JavaScript string length (UTF-16 code units), as used by the server."""
    return len(value.encode("utf-16-le", errors="surrogatepass")) // 2


def text_field(name: str, value: str | None, minimum: int = 0, maximum: int = 0) -> str:
    value = (value or "").strip()
    size = length(value)
    if size < minimum or size > maximum:
        raise ValidationError(f"{name} must be {minimum}-{maximum} characters (got {size}).")
    if any(ord(c) < 32 and c not in "\t\n\r" for c in value):
        raise ValidationError(f"{name} contains control characters.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValidationError(f"{name} is not valid Unicode text.") from None
    return value


def https_url(name: str, value: str) -> str:
    value = value.strip()
    if not value:
        raise ValidationError(f"{name} is required: give a public https:// URL.")
    if length(value) > 500:
        raise ValidationError(f"{name} must be at most 500 characters.")
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value) or "\\" in value:
        raise ValidationError(f"{name} must not contain spaces, control characters or backslashes.")
    try:
        value.encode("utf-8")
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        parts.port  # Raises ValueError for an invalid port.
    except (ValueError, UnicodeEncodeError):
        raise ValidationError(f"{name} is not a valid URL.") from None
    if parts.scheme.lower() != "https":
        raise ValidationError(
            f"{name} must be a public https:// URL. Host a local HTML game first, for example on GitHub Pages or Cloudflare Pages."
        )
    if parts.username is not None or parts.password is not None:
        raise ValidationError(f"{name} must not include a username or password.")
    host = host.rstrip(".")
    if not host:
        raise ValidationError(f"{name} needs a host name.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if not address.is_global:
            raise ValidationError(f"{name} must be public, not localhost or a private IP address.")
    else:
        try:
            ascii_host = host.encode("idna").decode("ascii")
        except UnicodeError:
            raise ValidationError(f"{name} has an invalid host name.") from None
        if (
            "." not in ascii_host
            or ascii_host == "localhost"
            or ascii_host.endswith((".localhost", ".local", ".internal"))
            or ascii_host == "metadata.google.internal"
            or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", ascii_host.rsplit(".", 1)[-1])
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in ascii_host.split("."))
        ):
            raise ValidationError(f"{name} must use a public host name, not localhost or a private address.")
    if host in {"your-game.example"} or "<" in value or ">" in value:
        raise ValidationError(f"{name} still contains a placeholder.")
    return value


def check_file(filename: str) -> None:
    path = Path(filename)
    if path.suffix.lower() not in {".html", ".htm"}:
        raise ValidationError("--file must be a local .html or .htm game file.")
    try:
        if not path.is_file():
            raise ValidationError(f"--file does not exist or is not a file: {path}")
        with path.open("rb") as handle:
            head = handle.read(65536)
    except OSError as error:
        raise ValidationError(f"Cannot read --file: {error}") from None
    if not re.search(rb"<\s*(?:!doctype\s+html|html|head|body|canvas|script)\b", head, re.I):
        raise ValidationError("--file does not look like an HTML game.")
    # Local files are only checked; NorGamer never receives them.


def build_payload(args: argparse.Namespace) -> dict:
    errors = []
    payload: dict = {}

    def add(key, fn):
        try:
            payload[key] = fn()
        except ValidationError as error:
            errors.append(str(error))

    add("name", lambda: text_field("--title", args.title, 2, 80))
    add("play_url", lambda: https_url("--url", args.url or ""))
    add("description", lambda: text_field("--description", args.description, 10, 300))
    for key, option in (
        ("author", "author"),
        ("author_url", "author_url"),
        ("source_url", "source_url"),
        ("ai_tool", "ai_tool"),
        ("cover_url", "cover_url"),
        ("video_url", "video_url"),
    ):
        value = getattr(args, option)
        if value is None:
            continue
        flag = "--" + option.replace("_", "-")
        if key.endswith("_url"):
            add(key, lambda flag=flag, value=value: https_url(flag, value))
        else:
            add(key, lambda flag=flag, value=value, key=key: text_field(flag, value, 0, 80 if key == "author" else 40))
        if key in payload and not payload[key]:
            del payload[key]

    raw_tags = []
    for group in args.tags or []:
        raw_tags.extend(re.split(r"[,，]", group))
    tags = []
    seen = set()
    for tag in raw_tags:
        tag = tag.strip()
        if tag and tag.casefold() not in seen:
            tags.append(tag)
            seen.add(tag.casefold())
    if args.made_with_asf and ASF_TAG.casefold() not in seen:
        tags.append(ASF_TAG)
    if len(tags) > 5:
        extra = " (including --made-with-asf)" if args.made_with_asf else ""
        errors.append(f"--tags: use at most 5 tags{extra}; got {len(tags)}.")
    for tag in tags:
        try:
            text_field(f"tag {tag!r}", tag, 1, 32)
        except ValidationError as error:
            errors.append(str(error))
    if tags:
        payload["tags"] = tags
    if args.file:
        try:
            check_file(args.file)
        except ValidationError as error:
            errors.append(str(error))
    if errors:
        raise ValidationError("\n".join(errors))
    return payload


def request_json(url: str, body: dict | None = None) -> tuple[int, dict]:
    headers = {"Accept": "application/json, text/event-stream", "User-Agent": USER_AGENT}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if body is not None else "GET")
    opener = urllib.request.build_opener(NoRedirect())
    try:
        try:
            response = opener.open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status = response.code if hasattr(response, "code") else response.status
            raw = response.read(1024 * 1024)
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        raise RequestError(f"Could not reach NorGamer: {error}") from None
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RequestError(f"NorGamer returned HTTP {status} with a non-JSON response.") from None
    if not isinstance(result, dict):
        raise RequestError(f"NorGamer returned HTTP {status} with an unexpected response.")
    return status, result


def emit_json(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def print_links(data: dict) -> None:
    if data.get("status_url"):
        print(f"Submission status: {data['status_url']}")
    if data.get("listed_url"):
        print(f"Game on NorGamer: {data['listed_url']}")
    if data.get("play_url"):
        print(f"Play: {data['play_url']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Submit a publicly hosted browser game to NorGamer. No account or API key is needed.",
        epilog="Use --dry-run first. This tool submits a link; it does not upload or host the HTML file.",
        allow_abbrev=False,
    )
    p.add_argument("--url", help="Public HTTPS URL where people can play the game")
    p.add_argument("--title", help="Game title, 2-80 characters")
    p.add_argument("--description", help="One-sentence description, 10-300 characters")
    p.add_argument("--author", help="Creator name or handle for public credit, up to 80 characters")
    p.add_argument("--author-url", help="Creator's public HTTPS profile URL")
    p.add_argument("--tags", action="append", default=[], metavar="TAGS",
                   help="Comma-separated tags; may be repeated. Up to 5 tags, 32 characters each")
    p.add_argument("--made-with-asf", action="store_true",
                   help="Add the optional '" + ASF_TAG + "' tag (counts toward the 5-tag limit)")
    p.add_argument("--source-url", help="Public HTTPS source repository URL")
    p.add_argument("--ai-tool", help="AI coding tool used, e.g. Claude, Codex, GPT, Cursor, Gemini or Other")
    p.add_argument("--cover-url", help="Public HTTPS cover image URL")
    p.add_argument("--video-url", help="Public HTTPS gameplay video URL")
    p.add_argument("--file", help="Check a local HTML game file without uploading it")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate locally and print the request; sends nothing")
    mode.add_argument("--status", metavar="SUBMISSION_ID", help="Read the status of an existing submission")
    mode.add_argument("--check-url", metavar="URL", help="Read whether a play URL was already submitted or listed")
    p.add_argument("--json", action="store_true", help="Print the result as JSON")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = parser.parse_args(argv)
    lookup = args.status is not None or args.check_url is not None
    submitted_something = False
    try:
        if args.status is not None or args.check_url is not None:
            if any((args.url, args.title, args.description, args.author, args.author_url, args.tags,
                    args.made_with_asf, args.source_url, args.ai_tool, args.cover_url, args.video_url, args.file)):
                raise ValidationError("--status and --check-url cannot be combined with submission fields.")
            if args.status is not None:
                if not re.fullmatch(r"ng_sub_[a-zA-Z0-9]{8,40}", args.status):
                    raise ValidationError("--status must be a submission id like ng_sub_ followed by letters and digits.")
                code, data = request_json(SUBMIT_URL + "/" + args.status)
            else:
                url = https_url("--check-url", args.check_url)
                code, rpc = request_json(MCP_URL, {
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "check_submission", "arguments": {"play_url": url}},
                })
                result = rpc.get("result")
                if code != 200 or not isinstance(result, dict) or not isinstance(result.get("structuredContent"), dict):
                    raise RequestError(f"NorGamer could not check that URL (HTTP {code}).")
                data = result["structuredContent"]
            if args.json:
                emit_json(data)
            else:
                print(f"Status: {data.get('status') or data.get('error') or 'unknown'}")
                if data.get("name"):
                    print(f"Title: {data['name']}")
                if data.get("message"):
                    print(data["message"])
                print_links(data)
            return 0 if 200 <= code < 300 and data.get("ok") is True else 1

        payload = build_payload(args)
        if args.dry_run:
            if args.json:
                emit_json({"dry_run": True, "method": "POST", "endpoint": SUBMIT_URL, "payload": payload})
            else:
                print("Dry run: input is valid locally. Nothing was sent to NorGamer.")
                print(f"POST {SUBMIT_URL}")
                emit_json(payload)
                print("The live URL and duplicate checks happen only when you submit.")
            return 0

        submitted_something = True
        code, data = request_json(SUBMIT_URL, payload)
        success = 200 <= code < 300 and data.get("ok") is True and bool(data.get("submission_id"))
        if args.json:
            emit_json(data)
        elif success:
            print(f"Submitted to NorGamer: {payload['name']}")
            print(f"Submission ID: {data['submission_id']}")
            print(f"Status: {data.get('status', 'queued')}")
            print_links({**payload, **data})
            print("NorGamer queues the game for capture, translation and listing. Check the status link for the game page.")
        else:
            print(f"Error (HTTP {code}): {data.get('message') or data.get('error') or 'Unexpected response from NorGamer.'}", file=sys.stderr)
            if data.get("submission_id"):
                print(f"Submission ID: {data['submission_id']}", file=sys.stderr)
            for key, label in (("status_url", "Submission status"), ("listed_url", "Game on NorGamer")):
                if data.get(key):
                    print(f"{label}: {data[key]}", file=sys.stderr)
        if success:
            return 0
        return 3 if code == 409 else 1
    except ValidationError as error:
        for line in str(error).splitlines():
            print(f"Error: {line}", file=sys.stderr)
        return 2
    except RequestError as error:
        print(f"Error: {error}", file=sys.stderr)
        if submitted_something and not lookup:
            print("Not retried automatically, because NorGamer may have received the submission. Check first with --check-url <play URL>.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
