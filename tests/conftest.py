"""Shared test setup.

No replays ship with this repository: replays carry players' BattleTags, chat and bank
data. Tests that need replays read them from the directory named by S2REPDUMP_REPLAYS
and are skipped when it is unset.
"""

import os
from pathlib import Path

import pytest
from s2repdump.proc import setup_logger

setup_logger(0, quiet=True)

_replays = os.environ.get('S2REPDUMP_REPLAYS')
REPLAYS_DIR = Path(_replays) if _replays else None


def _find_replays() -> list:
    if REPLAYS_DIR is None:
        return []
    if not REPLAYS_DIR.is_dir():
        # A typo would otherwise skip every replay test and look like a green run.
        raise pytest.UsageError(f'S2REPDUMP_REPLAYS is not a directory: {REPLAYS_DIR}')
    return sorted(REPLAYS_DIR.glob('**/*.SC2Replay'))


ALL_REPLAYS = _find_replays()
NO_REPLAYS = pytest.param(None, marks=pytest.mark.skip(reason='no replays under S2REPDUMP_REPLAYS'))


def replay_path(*parts) -> Path:
    """Path to a replay under S2REPDUMP_REPLAYS, or skip the test if it is not there."""
    if REPLAYS_DIR is None:
        pytest.skip('S2REPDUMP_REPLAYS is not set')
    path = REPLAYS_DIR.joinpath(*parts)
    if not path.is_file():
        pytest.skip(f'replay not available: {path.name}')
    return path


def any_replay() -> Path:
    """The first replay under S2REPDUMP_REPLAYS, or skip the test."""
    if not ALL_REPLAYS:
        pytest.skip('no replays under S2REPDUMP_REPLAYS')
    return ALL_REPLAYS[0]


def pytest_generate_tests(metafunc):
    """Parametrize any test that takes `replay_file` with every replay found."""
    if 'replay_file' in metafunc.fixturenames:
        metafunc.parametrize('replay_file', ALL_REPLAYS or [NO_REPLAYS], ids=lambda p: p.stem[:50] if p else 'none')
