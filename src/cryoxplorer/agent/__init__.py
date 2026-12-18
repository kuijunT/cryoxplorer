"""Private Linux workbench protocol over one local pipe or authenticated SSH channel."""

import argparse
import json
import os
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

from cryoxplorer.store import canonical

PROTOCOL = 1
MAX_MESSAGE = 4 * 1024 * 1024


def _reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def serve(agent, source, sink):
    """Process bounded newline-delimited JSON messages; stdout is reserved for replies."""
    while raw := source.readline(MAX_MESSAGE + 1):
        message_id = None
        try:
            if len(raw) > MAX_MESSAGE:
                raise ValueError("Request exceeds 4 MiB")
            envelope = json.loads(raw, parse_constant=_reject_constant)
            if (
                not isinstance(envelope, dict)
                or type(envelope.get("version")) is not int
                or envelope["version"] != PROTOCOL
            ):
                raise ValueError("Unsupported protocol version. Upgrade the client or agent.")
            if not isinstance(envelope.get("request_id"), str) or len(envelope["request_id"]) > 128:
                raise ValueError("Invalid protocol request ID")
            message_id = envelope.get("request_id")
            if not isinstance(envelope.get("op"), str) or not isinstance(envelope.get("data"), dict):
                raise ValueError("Expected an operation name and JSON data object")
            result = agent.handle(envelope["op"], envelope["data"])
            line = canonical({"version": PROTOCOL, "request_id": message_id, "result": result})
        except (
            OSError,
            RuntimeError,
            ValueError,
            OverflowError,
            AttributeError,
            TypeError,
            KeyError,
            IndexError,
            ImportError,
            subprocess.SubprocessError,
        ) as error:
            line = canonical(
                {
                    "version": PROTOCOL,
                    "request_id": message_id,
                    "error": str(error)[:2048],
                    "kind": type(error).__name__,
                }
            )
        sink.write((line + "\n").encode(errors="backslashreplace"))
        sink.flush()
        if len(raw) > MAX_MESSAGE:
            return 1
    return 0


def main(argv=None) -> int:
    """Start the Linux-only agent. It never listens on a network port."""
    parser = argparse.ArgumentParser(prog="cryox agent", description=__doc__)
    parser.add_argument("--config", type=Path, help="Trusted local agent JSON configuration")
    parser.add_argument("--check", action="store_true", help="Print environment information and exit")
    args = parser.parse_args(argv)
    if sys.platform != "linux":
        raise RuntimeError("The computational agent requires Linux")
    from cryoxplorer.agent.resources import Resources
    from cryoxplorer.agent.service import Agent

    resources = Resources.load(args.config)
    if args.check:
        print(json.dumps(Agent(resources).handle("check", {}), ensure_ascii=False, indent=2))
        return 0
    mask = os.umask(0o077)
    try:
        sink = sys.stdout.buffer
        with redirect_stdout(sys.stderr):
            return serve(Agent(resources), sys.stdin.buffer, sink)
    finally:
        os.umask(mask)
