"""Windowed entry point for the Windows portable executable."""

import ctypes
import sys
import tempfile
import time
from threading import Event


def _test_window(main) -> int:
    """Exercise the real WebView2 renderer, local API and demo data without opening a user's cache."""
    passed = Event()

    def inspect(window):
        try:
            if not window.events.loaded.wait(30):
                return
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not window.events.closed.is_set():
                if window.run_js(
                    "document.querySelector('[data-test=welcome-demo]:not(:disabled)')?.click();"
                    "!location.hash && document.querySelectorAll('.run-table tbody tr').length >= 5"
                ):
                    passed.set()
                    return
                time.sleep(0.25)
        finally:
            window.destroy()

    with tempfile.TemporaryDirectory(prefix="CryoXplorer-check-") as folder:
        main(["--desktop", "--data-dir", folder], desktop_ready=inspect)
    return 0 if passed.is_set() else 2


def run() -> int:
    """Always open the local desktop UI. Never accept a URL or custom web directory."""
    checking = sys.argv[1:] == ["--self-test"]
    try:
        from cryox_client.launcher import main

        if checking:
            return _test_window(main)
        main(["--desktop"])
        return 0
    except (Exception, SystemExit) as exc:
        # The GUI has no terminal. Do not expose internal URLs, paths or credentials in dialogs.
        if not checking and sys.platform == "win32":
            message = (
                "无法启动 CryoXplorer 桌面窗口。\n"
                "请确认已完整解压，且已安装 Microsoft Edge WebView2 运行时和 .NET Framework 4.8。\n"
                "可使用同目录的 CryoXplorer-Browser.cmd 打开浏览器版。\n\n"
                "Unable to start the desktop window. Check the extracted files, WebView2 Runtime "
                "and .NET Framework 4.8. You can also run CryoXplorer-Browser.cmd.\n\n"
                f"{type(exc).__name__}"
            )
            ctypes.windll.user32.MessageBoxW(None, message, "CryoXplorer", 0x10)
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
