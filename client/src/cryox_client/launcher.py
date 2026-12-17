"""Start a private loopback server and launch the browser or optional desktop window."""

import argparse
import importlib
import secrets
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn
from uvicorn.config import LOGGING_CONFIG

from cryox_client import __version__
from cryox_client.api import create_app
from cryox_client.settings import data_dir


def _serve_desktop(server, listener, url, *, on_ready=None):
    """Serve the same authenticated app until the native window closes."""
    try:
        webview = importlib.import_module("webview")
    except ImportError as error:
        raise SystemExit("Install the client desktop extra and a supported WebView runtime.") from error
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["ALLOW_FILE_URLS"] = False
    windows = sys.platform == "win32"
    options: dict[str, object] = {"private_mode": True}
    if windows:
        options["gui"] = "edgechromium"
        icon = Path(__file__).with_name("static") / "crystal.ico"
        if icon.is_file():
            options["icon"] = str(icon)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError("The local client did not start.")
            thread.join(timeout=0.02)
        window = webview.create_window(
            "CryoXplorer", url, width=1440, height=930, min_size=(960, 670), maximized=windows
        )
        if windows:
            # pywebview may silently select the legacy MSHTML engine when WebView2 is missing.
            window.events.initialized += _require_webview2
        if on_ready is not None:
            options.update(func=on_ready, args=(window,))
        webview.start(**options)
        if windows and webview.renderer != "edgechromium":
            raise RuntimeError("Microsoft Edge WebView2 Runtime is required.")
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def _require_webview2(renderer):
    """Cancel window creation before loading the private session in any legacy renderer."""
    return renderer == "edgechromium"


def main(argv=None, *, desktop_ready=None):
    """Bind before launching, so an unrelated local server cannot capture a startup session."""
    parser = argparse.ArgumentParser(prog="cryox-client", description=__doc__)
    parser.add_argument("--version", action="version", version=f"cryox-client {__version__}")
    parser.add_argument("--data-dir", type=Path, default=data_dir())
    parser.add_argument("--static", type=Path, default=Path(__file__).parent / "static")
    parser.add_argument("--port", type=int, default=0)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--no-browser", action="store_true")
    mode.add_argument("--desktop", action="store_true")
    args = parser.parse_args(argv)
    if not (args.static / "index.html").is_file():
        parser.error("Missing bundled web assets. Run npm run build in frontend/ before starting from source.")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", args.port))
        listener.listen(128)
        port = listener.getsockname()[1]
        token = secrets.token_urlsafe(32)
        url = f"http://127.0.0.1:{port}/#session={token}"
        # Windows GUI processes have no console streams for Uvicorn's default formatters.
        config = uvicorn.Config(
            create_app(args.data_dir, token, port, args.static),
            host="127.0.0.1",
            port=port,
            access_log=False,
            proxy_headers=False,
            ws="none",
            log_level="warning",
            log_config=None if args.desktop else LOGGING_CONFIG,
        )
        server = uvicorn.Server(config)
        if args.desktop:
            _serve_desktop(server, listener, url, on_ready=desktop_ready)
        else:
            print("CryoXplorer · Ctrl+C to close the client. Keep this terminal open for SSH.", flush=True)
            if args.no_browser or not webbrowser.open(url):
                print(f"Private session (do not share): {url}", flush=True)
            try:
                server.run(sockets=[listener])
            except KeyboardInterrupt:
                return 0


if __name__ == "__main__":
    main()
