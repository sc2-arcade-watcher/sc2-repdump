import pytest
from s2repdump.parser import parse_replay
from s2repdump.types import EGameResult
from tests.conftest import REPLAYS_DIR


def replay_path(subdir, name):
    path = REPLAYS_DIR / subdir / name
    if not path.exists():
        pytest.skip(f"Replay not available: {name}")
    return str(path)


class TestEGameResultEnum:
    """EGameResult IntEnum behaves as expected."""

    def test_int_values(self):
        assert EGameResult.UNKNOWN == 0
        assert EGameResult.WIN == 1
        assert EGameResult.LOSS == 2
        assert EGameResult.UNDECIDED == 3

    def test_construct_from_int(self):
        assert EGameResult(1) == EGameResult.WIN
        assert EGameResult(2) == EGameResult.LOSS
        assert EGameResult(3) == EGameResult.UNDECIDED

    def test_int_comparison(self):
        assert EGameResult.WIN == 1
        assert EGameResult.LOSS == 2


class TestIncompleteGameResult:
    """Star Battle Reloaded - [Test] - left.SC2Replay — game ended by player leaving."""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.result = parse_replay(
            replay_path("sbr-test-2026", "Star Battle Reloaded - [Test] - left.SC2Replay")
        )

    def test_all_players_undecided(self):
        for p in self.result.players:
            assert p.result == EGameResult.UNDECIDED

    def test_team_ids_present(self):
        for p in self.result.players:
            assert p.team_id is not None

    def test_multiple_teams(self):
        team_ids = set(p.team_id for p in self.result.players)
        assert len(team_ids) >= 2
