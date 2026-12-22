"""Start a private loopback server and launch the browser or optional desktop window."""

import argparse
import importlib
import secrets
import socket
import sys
import threading
from functools import partial
from pathlib import Path

from matcsg_client import __version__

_STARTUP_TIMEOUT = 15


def _server(args, token, port, notify, ready=None):
    """Load the API on the calling thread and signal readiness after Uvicorn accepts connections."""
    notify("backend_start")
    import uvicorn
    from uvicorn.config import LOGGING_CONFIG

    from matcsg_client.api import create_app
    from matcsg_client.connections import windowed
    from matcsg_client.settings import data_dir

    notify("backend_imported")
    app = create_app(args.data_dir or data_dir(), token, port, args.static)
    app.state.workbench.desktop_ssh = args.desktop and windowed()
    notify("quick_check_ns", app.state.workbench.index.quick_check_ns)
    notify("app_created")
    # Windows GUI processes have no console streams for Uvicorn's default formatters.
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        access_log=False,
        proxy_headers=False,
        ws="none",
        log_level="warning",
        log_config=None if args.desktop else LOGGING_CONFIG,
    )
    if ready is None:
        return uvicorn.Server(config)

    class DesktopServer(uvicorn.Server):
        """Signal the renderer only after Uvicorn has adopted the bound socket."""

        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                notify("server_ready")
                ready.set()

        async def shutdown(self, sockets=None):
            app.state.workbench.interrupt_desktop()
            await super().shutdown(sockets=sockets)

    return DesktopServer(config)


def _serve_desktop(make_server, listener, url, *, on_ready=None, notify=None):
    """Overlap API startup with native initialization, gating navigation on both."""
    ready = threading.Event()
    stopping = threading.Event()
    server = None
    failure = None

    def serve():
        nonlocal server, failure
        try:
            server = make_server(ready)
            try:
                if not stopping.is_set():
                    server.run(sockets=[listener])
            finally:
                # An early cancellation or Uvicorn setup error can bypass ASGI shutdown.
                if not server.started:
                    work = server.config.app.state.workbench
                    if not work.closing.is_set():
                        work.close()
        except (Exception, SystemExit) as error:
            failure = error
        finally:
            ready.set()  # Also unblock the GUI if initialization failed.

    def wait_for_server():
        if not ready.wait(_STARTUP_TIMEOUT):
            raise TimeoutError("The local client did not start in time.")
        if failure is not None or server is None or not server.started or not thread.is_alive():
            raise RuntimeError("The local client did not start.") from failure

    thread = threading.Thread(target=serve, name="matcsg-api", daemon=True)
    thread.start()
    try:
        _open_window(url, wait_for_server, on_ready, notify)
    finally:
        stopping.set()
        if server is not None:
            server.should_exit = True
        thread.join(timeout=10)


def _open_window(url, wait_for_server, on_ready, notify):
    """Load the native renderer on the main thread and veto unsafe navigation."""
    if notify:
        notify("webview_import")
    try:
        webview = importlib.import_module("webview")
    except ImportError as error:
        raise SystemExit("Install the client desktop extra and a supported WebView runtime.") from error
    if notify:
        notify("webview_imported")
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["ALLOW_FILE_URLS"] = False
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    windows = sys.platform == "win32"
    blocked = None

    def initialize(renderer):
        # pywebview catches callback exceptions. Only an explicit False vetoes navigation.
        nonlocal blocked
        try:
            if renderer != "edgechromium":
                raise RuntimeError("Microsoft Edge WebView2 Runtime is required.")
            if notify:
                notify("renderer_initialized")
            wait_for_server()
        except Exception as error:
            blocked = error
            return False
        return True

    options: dict[str, object] = {"private_mode": True}
    if windows:
        options["gui"] = "edgechromium"
        icon = Path(__file__).with_name("static") / "crystal.ico"
        if icon.is_file():
            options["icon"] = str(icon)
    else:
        wait_for_server()

    # create_window only declares the window. The Windows backend loads .NET
    # during start(), then invokes initialized synchronously before creating the form.
    window = webview.create_window("MATCSG", url, width=1440, height=930, min_size=(960, 670), maximized=windows)
    if windows:
        window.events.initialized += initialize
        if notify:
            window.events.before_show += lambda: notify("before_show")
            window.events.shown += lambda: notify("shown")
            window.events.before_load += lambda: notify("navigation_complete")
            notify("webview_start")
    if on_ready is not None:
        options.update(func=on_ready, args=(window,))
    webview.start(**options)
    if blocked is not None:
        raise blocked
    if windows and webview.renderer != "edgechromium":
        raise RuntimeError("Microsoft Edge WebView2 Runtime is required.")


def main(argv=None, *, desktop_ready=None, desktop_event=None):
    """Bind before launching. The desktop entry can observe lifecycle events without receiving the URL."""
    parser = argparse.ArgumentParser(prog="matcsg-client", description=__doc__)
    parser.add_argument("--version", action="version", version=f"matcsg-client {__version__}")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--apply", action="store_true", help="Copy validated preferences with --migrate-from")
    parser.add_argument("--static", type=Path, default=Path(__file__).parent / "static")
    parser.add_argument("--port", type=int, default=0)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--no-browser", action="store_true")
    mode.add_argument("--desktop", action="store_true")
    mode.add_argument("--migrate-from", type=Path, metavar="DIRECTORY", help="Preview import of client preferences")
    args = parser.parse_args(argv)
    if args.migrate_from is not None:
        from matcsg_client.migration import migrate
        from matcsg_client.settings import data_dir

        destination = args.data_dir or data_dir()
        try:
            files = migrate(args.migrate_from, destination, apply=args.apply)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print("Copied" if args.apply else "Preview only (use --apply to copy)", ", ".join(files), "->", destination)
        return
    if args.apply:
        parser.error("--apply requires --migrate-from")
    if not (args.static / "index.html").is_file():
        parser.error("Missing bundled web assets. Run npm run build in frontend/ before starting from source.")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", args.port))
        listener.listen(128)
        port = listener.getsockname()[1]
        token = secrets.token_urlsafe(32)
        url = f"http://127.0.0.1:{port}/#session={token}"
        make_server = partial(_server, args, token, port, desktop_event or (lambda *args: None))
        if args.desktop:
            _serve_desktop(make_server, listener, url, on_ready=desktop_ready, notify=desktop_event)
        else:
            import webbrowser

            server = make_server()
            print("MATCSG · Ctrl+C to close the client. Keep this terminal open for SSH.", flush=True)
            if args.no_browser or not webbrowser.open(url):
                print(f"Private session (do not share): {url}", flush=True)
            try:
                server.run(sockets=[listener])
            except KeyboardInterrupt:
                return 0


if __name__ == "__main__":
    main()
