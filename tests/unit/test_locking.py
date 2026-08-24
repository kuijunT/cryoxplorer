from pathlib import Path

import pytest

from airss_benchmark.locking import file_lock


def test_nonblocking_file_lock_rejects_concurrent_holder(tmp_path: Path) -> None:
    lock_path = tmp_path / "task.lock"

    with file_lock(lock_path):
        with pytest.raises(RuntimeError, match="其他进程"):
            with file_lock(lock_path, blocking=False):
                pass

    with file_lock(lock_path, blocking=False):
        assert lock_path.is_file()
