"""Battle lobby decoding: invariants over every fixture, failure modes, CLI output.

Replay-based tests read S2REPDUMP_REPLAYS (see tests/conftest.py). Named replays
are the maintainers' local fixtures; with other replays those tests skip.
"""

import json
from types import SimpleNamespace

import pytest
from mpyq import MPQArchive
from s2protocol import versions

from s2repdump import battlelobby_types
from s2repdump.battlelobby import (
    BattleLobbyDecodeError, _CACHE_HANDLE_IDS, _Decoder, _FALLBACK_TABLES, _TABLES,
    decode_battle_lobby, json_value, supported_builds,
)
from s2repdump.battlelobby_fallback import PROFILES, profile_for_replay_build
from s2repdump.bin.dump import dump
from s2repdump.handles import CacheHandle, FourCC, convert_fourcc
from s2repdump.reader import setup_battle_lobby
from s2repdump.types import S2Replay
from tests.conftest import any_replay, replay_path

# SC2 base build -> the BSN schema its lobby decodes with. 95841 is the first
# fixture build written by a 96883-schema server.
SCHEMA_BY_REPLAY_BUILD = {
    84643: 94137, 86383: 94137, 91115: 94137, 93333: 94137, 94137: 94137,
    95248: 94137, 95299: 94137,
    95841: 96883, 96826: 96883, 96883: 96883, 97563: 96883,
}


def lobby_bytes(path):
    return MPQArchive(str(path)).read_file('replay.server.battlelobby')


def replay_build(path):
    archive = MPQArchive(str(path))
    header = versions.latest().decode_replay_header(archive.header['user_data_header']['content'])
    return header['m_version']['m_baseBuild']


def test_vendored_schema_is_consistent():
    types = battlelobby_types.PROTOCOL_TYPES
    assert set(battlelobby_types.PROTOCOL_ROOTS) == set(types)
    assert set(battlelobby_types.PROTOCOL_ALIASES.values()) <= set(types)
    assert set(battlelobby_types.TYPE_NAMES) == set(types)
    for build, root in battlelobby_types.PROTOCOL_ROOTS.items():
        assert battlelobby_types.TYPE_NAMES[build][root] == battlelobby_types.ROOT_NAME
        for type_id, (kind, args) in types[build].items():
            refs = {'_struct': lambda: [f[1] for f in args[0]],
                    '_choice': lambda: [v[1] for v in args[1].values()],
                    '_array': lambda: [args[1]],
                    '_optional': lambda: [args[0]]}.get(kind, lambda: [])()
            assert set(refs) <= set(types[build]), (build, type_id)
    assert supported_builds() == [94137, 96883, 96921]


def test_inferred_profiles_leave_vendored_table_unchanged():
    assert tuple(PROFILES) == (47185, 54518, 64469, 70154, 75689, 77379, 81009)
    original = battlelobby_types.PROTOCOL_TYPES[94137]
    assert any(field[0] == 'm_teamNames' for field in original[8085][1][0])
    assert all(not any(field[0] == 'm_teamNames' for field in profile[8085][1][0])
               for profile_id, profile in PROFILES.items() if profile_id != 81009)
    assert [profile[4569][1][0][1] for profile in PROFILES.values()] == [9, 9, 9, 13, 13, 16, 16]
    assert profile_for_replay_build(78285) == 77379
    assert profile_for_replay_build(81009) == 81009
    assert profile_for_replay_build(80000) is None


def test_zero_cache_handle_is_only_a_fallback_sentinel():
    type_id = next(iter(_CACHE_HANDLE_IDS[94137]))
    raw = bytes(CacheHandle.SIZE)
    strict = _Decoder(raw, _TABLES[94137], _CACHE_HANDLE_IDS[94137])
    with pytest.raises(ValueError, match='Cache handle prefix'):
        strict.instance(type_id)
    fallback = _Decoder(raw, _FALLBACK_TABLES[81009], _CACHE_HANDLE_IDS[94137],
                        allow_zero_cache_handle=True)
    assert fallback.instance(type_id) is None
    malformed = bytearray(raw)
    malformed[-1] = 1
    fallback = _Decoder(bytes(malformed), _FALLBACK_TABLES[81009], _CACHE_HANDLE_IDS[94137],
                        allow_zero_cache_handle=True)
    with pytest.raises(ValueError, match='Cache handle prefix'):
        fallback.instance(type_id)


def test_invariants(replay_file):
    build = replay_build(replay_file)
    if build not in SCHEMA_BY_REPLAY_BUILD:
        pytest.skip(f'no expected schema recorded for base build {build}')
    content = lobby_bytes(replay_file)
    lobby = decode_battle_lobby(content)

    assert lobby.schema == SCHEMA_BY_REPLAY_BUILD[build]
    assert not lobby.inferred
    assert lobby.raw == content
    assert 0 <= lobby.padding_bits < 8
    if lobby.schema == 96883:
        # 96921 is an alias: selecting it explicitly decodes identically.
        assert decode_battle_lobby(content, protocol_build=96921).value == lobby.value

    # Root fields, then StartGameRequest's, each tile their parent without gaps.
    ranges = lobby.field_ranges
    roots = [path for path in ranges if '.' not in path]
    assert roots[:2] == ['StartGameRequest', 'm_randomSeed']
    offset = 0
    for path in roots:
        assert ranges[path][0] == offset
        offset += ranges[path][1]
    assert offset + lobby.padding_bits == len(content) * 8
    children = [path for path in ranges if path.startswith('StartGameRequest.')]
    assert children[0] == 'StartGameRequest.StartRequest'
    offset = 0
    for path in children:
        assert ranges[path][0] == offset
        offset += ranges[path][1]
    assert offset == ranges['StartGameRequest'][1]

    request = lobby.start_game_request
    assert list(request) == ['StartRequest', 'm_mapLink', 'm_mapInfoList',
                             'm_headerCacheHandles', 'm_resourceMap', 'm_accessMatrix']
    assert all(isinstance(h, CacheHandle) and h.purpose == 's2mh' for h in request['m_headerCacheHandles'])
    assert lobby.clients
    json.dumps(json_value(lobby.value), allow_nan=False)


def test_explicit_build_selection():
    content = lobby_bytes(replay_path('sbpro', '51710.SC2Replay'))
    assert decode_battle_lobby(content, protocol_build=96883).schema == 96883
    assert decode_battle_lobby(content, protocol_build=96921).schema == 96883
    with pytest.raises(BattleLobbyDecodeError, match='StartGameRequest'):
        decode_battle_lobby(content, protocol_build=94137)  # wrong schema: the 2 extra Bools misalign it
    with pytest.raises(BattleLobbyDecodeError, match='No battle lobby schema for BSN build 1'):
        decode_battle_lobby(content, protocol_build=1)


@pytest.mark.parametrize('mangle, message', [
    (lambda c: c[:100], 'does not decode'),
    (lambda c: c + b'\0\0', 'bytes left after the root'),
    (lambda c: c[:-1] + bytes([c[-1] | 0x80]), 'padding bits are not zero'),
    (lambda c: b'', 'does not decode'),
])
def test_rejects_malformed(mangle, message):
    content = lobby_bytes(replay_path('sbpro', '51710.SC2Replay'))  # 6 padding bits
    with pytest.raises(BattleLobbyDecodeError, match=message):
        decode_battle_lobby(mangle(content))


def test_lenient_fallback_keeps_handles():
    content = lobby_bytes(any_replay())
    truncated = content[:2000]
    replay = S2Replay()
    replay.init_data = {'m_syncLobbyState': {'m_gameDescription': {'m_mapAuthorName': b'2'}}}

    lobby = setup_battle_lobby(replay, truncated)
    assert replay.battle_lobby is None
    assert replay.battle_players is None  # match_battle_tags falls back to the byte scan
    assert lobby.resource_handles.s2ma  # the raw handle scan still works
    with pytest.raises(BattleLobbyDecodeError):
        setup_battle_lobby(replay, truncated, strict=True)


def test_fourcc_and_cache_handle():
    assert convert_fourcc(b'\0\0S2') == 'S2'
    assert FourCC.from_raw(b'\0\0S2').text == 'S2'
    assert FourCC.from_raw(b'\x04\x98\x92\xda').text is None
    assert json_value(FourCC.from_raw(b'\x04\x98\x92\xda')) == 0x049892DA
    raw = b's2ma\0\0EU' + bytes(range(32))
    handle = CacheHandle.parse(raw)
    assert (handle.purpose, handle.region, handle.hash) == ('s2ma', 'EU', bytes(range(32)).hex())
    assert handle.url == f'https://eu-s2-depot.classic.blizzard.com/{handle.hash}.s2ma'
    with pytest.raises(ValueError):
        CacheHandle.parse(raw[:-1])
    with pytest.raises(ValueError):
        CacheHandle.parse(b'\0' * 40)


def run_cli(path, capsys, sections, metadata=False):
    dump(SimpleNamespace(replay_file=str(path), strict=False, decode=sections, metadata=metadata,
                         json_compact=True, sc2bank_compact=False))
    return json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('fixture', ['sbpro/6182', 'sbpro/51710'])
def test_cli(fixture, capsys):
    path = replay_path(f'{fixture}.SC2Replay')
    plain = run_cli(path, capsys, ['lobby', 'battlelobby'])
    assert set(plain['lobby']) == {'players', 'resource_handles'}
    assert set(plain['lobby']['resource_handles']) == {'s2mh', 's2mv', 's2ml', 's2ma'}

    data = plain['battlelobby']
    request = data['StartGameRequest']
    played = request['m_mapInfoList'][-1]
    assert played['m_authorToonHandle']['m_programId'] == 'S2'
    assert set(request['StartRequest']['m_mapCacheHandles'][0]) == {'purpose', 'region', 'hash', 'url'}
    assert isinstance(data['m_clientInfoList'][0]['m_toonName']['m_name'], str)
    assert isinstance(data['m_randomSeed'], dict) and set(data['m_randomSeed']) == {'base64'}

    detailed = run_cli(path, capsys, ['lobby', 'battlelobby'], metadata=True)
    assert detailed['lobby'] == plain['lobby']
    assert detailed['battlelobby']['data'] == data
    meta = detailed['battlelobby']['metadata']
    content = lobby_bytes(path)
    assert meta['raw_hex'] == content.hex()
    assert meta['length_bytes'] == len(content)
    assert meta['schema'] == decode_battle_lobby(content).schema
    assert meta['schema_source'] == 'vendored BSN'
    start = meta['field_ranges']['StartGameRequest.StartRequest']
    assert start['offset_bits'] == 0 and start['length_bits'] > 0
    assert meta['padding_bits'] < 8
