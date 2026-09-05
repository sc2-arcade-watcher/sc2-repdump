"""Make the package importable without installing it, and skip it when unprovisioned.

The sys.path insert mirrors packages/sbr-tools/conftest.py: pytest's default import mode
puts the *test file's* directory on sys.path, not the package root, so `import s2repdump`
resolves when pytest runs from inside packages/s2repdump but not when it runs from the
repo root across every package.

Unlike sbr-tools this package has real dependencies. On a box that has not run
`deno task py-setup` they are absent, and importing tests/conftest.py would raise at
collection time — failing `deno task test-py` for sbr-tools too. collect_ignore_glob is
pytest's documented way to drop a subtree from collection:
https://docs.pytest.org/en/stable/example/pythoncollection.html#customizing-test-collection
"""

import importlib
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))

collect_ignore = []
try:
    # Probe the real import chain rather than any single dependency. Checking one name
    # is not enough: s2protocol is present system-wide on some boxes while structlog is
    # not, so a find_spec("s2protocol") guard passes and then collection dies anyway.
    # This asks the only question that matters — can the suite import at all?
    importlib.import_module("s2repdump.proc")
except ImportError:
    # Skip rather than error. Run `deno task py-setup` to provision this package.
    # Must name the directory, not a glob into it: pytest matches these against the path
    # it is about to descend into, so "tests/*" never prevents entering "tests".
    collect_ignore = ["tests"]
