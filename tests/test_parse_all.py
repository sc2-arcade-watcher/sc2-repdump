from s2repdump.parser import parse_replay


def test_parse_all_structured_sections(replay_file):
    result = parse_replay(str(replay_file))

    # info
    assert result.info is not None
    assert result.info.title is not None
    assert result.info.base_build > 0
    assert result.info.elapsed_game_loops > 0
    assert result.info.game_length
    assert result.info.timestamp > 0

    # players
    assert len(result.players) >= 2
    for p in result.players:
        assert p.name

    # lobby
    assert result.lobby is not None
    assert result.lobby.resource_handles is not None

    # attributes
    assert result.attributes is not None
    assert result.attributes.map_namespace > 0
    assert len(result.attributes.game) > 0
    assert len(result.attributes.players) >= 2

    # banks
    assert result.banks is not None

    # fingerprint
    fp = result.fingerprint
    if fp is not None:
        assert len(fp.hash) == 64
        assert fp.map_namespace > 0
        assert len(fp.player_handles) >= 1
        assert fp.sync_time > 0
