import sys

if sys.version_info >= (3, 12):
    from s2repdump import _imp_compat
    sys.modules['imp'] = _imp_compat
