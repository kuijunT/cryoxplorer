"""Console entry point used by PyInstaller, preserving the terminal for OpenSSH."""

from cryox_client.launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
