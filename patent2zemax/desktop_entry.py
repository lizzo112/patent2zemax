"""GUI entry and isolated ZOS-API entry, also used by the frozen executable."""
import os
import sys
from pathlib import Path


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--self-test':
        from patent2zemax.desktop_smoke import run
        return run(Path(sys.argv[2]))
    if len(sys.argv) == 5 and sys.argv[1] == '--worker':
        from patent2zemax.desktop_service import worker_main
        return worker_main(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    from patent2zemax.desktop import launch
    return launch()


if __name__ == '__main__':
    # Qt / pythonnet can be imported by a packaged process without a console.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')
    raise SystemExit(main())
