from pathlib import Path
from s2repdump.proc import setup_logger

setup_logger(0, quiet=True)

REPLAYS_DIR = Path(__file__).parent / "fixtures" / "replays"


def get_replay_files():
    if not REPLAYS_DIR.exists():
        return []
    return sorted(REPLAYS_DIR.glob("**/*.SC2Replay"))


ALL_REPLAYS = get_replay_files()


def pytest_generate_tests(metafunc):
    """Auto-parametrize any test requesting a `replay_file` fixture with all discovered replays."""
    if "replay_file" in metafunc.fixturenames:
        metafunc.parametrize(
            "replay_file",
            ALL_REPLAYS,
            ids=lambda p: p.stem[:50],
        )
