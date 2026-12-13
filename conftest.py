"""Make the package importable from a source checkout without installing it.

pytest's default import mode puts the test file's directory on sys.path, not the
repository root, so `import s2repdump` needs this insert when the package is not installed.
https://docs.pytest.org/en/stable/explanation/pythonpath.html
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
