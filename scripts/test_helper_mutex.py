import subprocess
import sys

from src.updates.mutex import helper_mutex, update_mutex


def main() -> None:
    with update_mutex() as lifecycle:
        assert lifecycle

        with helper_mutex() as helper:
            assert helper
            print("PASS: Independent mutexes")

            with helper_mutex() as recursive:
                assert recursive
                print("PASS: Recursive acquisition")

            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from src.updates.mutex import helper_mutex; "
                    "exec('with helper_mutex() as acquired:\\n"
                    "    assert not acquired')",
                ],
                check=False,
                timeout=15,
            )

            assert result.returncode == 0
            print("PASS: Concurrent helper rejected")

    with helper_mutex() as acquired:
        assert acquired
        print("PASS: Mutex released")

    print("PASS: All mutex tests completed")


if __name__ == "__main__":
    main()
