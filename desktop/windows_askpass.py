"""Windowed SSH_ASKPASS entry. Never send exceptions or diagnostics to the SSH pipe."""

import sys

if __name__ == "__main__":
    try:
        from matcsg_client.connections.askpass import main

        code = main()
    except Exception:
        # The launcher's sole output channel is the private answer pipe.
        code = 1
    sys.exit(code)
