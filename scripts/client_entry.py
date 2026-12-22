"""Console entry point used by PyInstaller, preserving the terminal for OpenSSH."""

from matcsg_client.launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
