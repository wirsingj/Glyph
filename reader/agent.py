"""Explicit local agent registration/claim/result bridge; no automatic generation."""

import argparse
import base64
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

from .server import MAX_RESULT_BYTES, read_bounded


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def invoke(state_dir: Path, action: str, body: dict):
    connection = json.loads(read_bounded(state_dir / "connection.json", 8192))
    url = connection["url"]
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.username or parsed.password or not parsed.port:
        raise ValueError("Reader connection must be a loopback HTTP endpoint.")
    token = connection["token"]
    if not isinstance(token, str) or not token:
        raise ValueError("Reader connection token is missing.")
    request = Request(url.rstrip("/") + "/api/agent/" + action, data=json.dumps(body).encode("utf-8"),
                      headers={"Content-Type": "application/json", "X-Glyph-Token": token}, method="POST")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=30) as response:
        data = response.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError("Reader response exceeds the supported limit.")
    return json.loads(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    register = commands.add_parser("register")
    register.add_argument("--id", required=True)
    register.add_argument("--name", required=True)
    register.add_argument("--capabilities", nargs="+", required=True)
    register.add_argument("--profile", action="append", metavar="KIND=PROFILE",
                          help="Declare an exact supported profile; repeat for every advertised kind/profile.")
    next_job = commands.add_parser("next")
    next_job.add_argument("--id", required=True)
    complete = commands.add_parser("complete")
    complete.add_argument("--id", required=True)
    complete.add_argument("--job", required=True)
    complete.add_argument("--result", type=Path, required=True)
    complete.add_argument("--lease-token", required=True)
    fail = commands.add_parser("fail")
    fail.add_argument("--id", required=True)
    fail.add_argument("--job", required=True)
    fail.add_argument("--error", required=True)
    fail.add_argument("--lease-token", required=True)
    args = parser.parse_args(argv)
    body = {"id": args.id}
    try:
        if args.command == "register":
            body.update(name=args.name, capabilities=args.capabilities)
            if args.profile is not None:
                profiles = {}
                for declaration in args.profile:
                    kind, separator, profile = declaration.partition("=")
                    if not separator or kind not in args.capabilities or not profile:
                        raise ValueError("Each profile must use an advertised KIND=PROFILE.")
                    profiles.setdefault(kind, []).append(profile)
                if set(profiles) != set(args.capabilities):
                    raise ValueError("Declare at least one profile for every advertised kind.")
                body["profiles"] = profiles
        elif args.command in ("complete", "fail"):
            body["job_id"] = args.job
            if args.lease_token:
                body["lease_token"] = args.lease_token
            if args.command == "complete":
                body["result_base64"] = base64.b64encode(read_bounded(args.result, MAX_RESULT_BYTES)).decode("ascii")
            else:
                body["error"] = args.error
        print(json.dumps(invoke(args.state_dir, args.command, body), ensure_ascii=False, indent=2))
        return 0
    except HTTPError as exc:
        try:
            message = json.loads(exc.read(8192)).get("error", str(exc))
        except (ValueError, UnicodeError):
            message = str(exc)
        print(f"reader.agent: {message}", file=sys.stderr)
    except (OSError, ValueError, KeyError, URLError) as exc:
        print(f"reader.agent: {exc}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
