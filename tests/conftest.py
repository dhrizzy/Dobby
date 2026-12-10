import pytest

from dobby.core import tools


def need(*names):
    missing = [n for n in names if not tools.find(n)]
    return pytest.mark.skipif(bool(missing), reason=f"tools not installed: {missing}")
