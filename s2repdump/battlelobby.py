"""Decode `replay.server.battlelobby`, the server's OnlineStartGameRequest.

The member is one bit-packed `Battlenet::Event::S2GameEngine::OnlineStartGameRequest`:
the dependency chain and per-map info, cache handles, attribute definitions and a
ClientInfo per client. Its schema comes from the game's own BSN protocol tables and
is vendored as `battlelobby_types.py` (see the README, "Battle lobby").

The schema differs between BSN builds and a replay does not say which one wrote it,
so every distinct schema is tried and exactly one has to fit: decode without error,
consume the member to its last byte, and leave only zero padding bits.
"""

import base64
import struct
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from s2protocol.decoders import BitPackedDecoder, CorruptedError, TruncatedError

from s2repdump.battlelobby_types import PROTOCOL_ALIASES, PROTOCOL_ROOTS, PROTOCOL_TYPES, TYPE_NAMES
from s2repdump.handles import CacheHandle, FourCC
from s2repdump.types import ReplayBattlePlayer

# Bit ranges are recorded for fields this many struct levels deep: the root's fields
# and theirs (e.g. `StartGameRequest.StartRequest`, `m_instanceHandle.m_serverEpoch`).
TRACE_DEPTH = 2

CACHE_HANDLE_TYPE = 'Battlenet::Cache::Handle'

_DECODE_ERRORS = (CorruptedError, TruncatedError, IndexError, KeyError, TypeError, ValueError)


class BattleLobbyDecodeError(ValueError):
    """The member does not decode under any known battle lobby schema."""


@dataclass
class BattleLobby:
    """A decoded OnlineStartGameRequest.

    `value` mirrors the schema: dicts for structs, lists for arrays, None for an
    absent optional, `{variant: value}` for a choice. Blobs and strings stay
    `bytes`; FourCCs are `FourCC`; cache handles are `CacheHandle`.
    """
    schema: int
    value: dict
    field_ranges: Dict[str, Tuple[int, int]]  # dotted path -> (offset_bits, length_bits)
    padding_bits: int
    raw: bytes

    @property
    def start_game_request(self) -> dict:
        return self.value['StartGameRequest']

    @property
    def clients(self) -> List[dict]:
        return self.value['m_clientInfoList']


class _Decoder(BitPackedDecoder):
    """s2protocol's bit-packed decoder with bytes-typed primitives and cache handles."""

    def __init__(self, contents: bytes, typeinfos: list, cache_handle_ids: frozenset):
        super().__init__(contents, typeinfos)
        self._cache_handle_ids = cache_handle_ids

    def instance(self, typeid):
        value = super().instance(typeid)
        if typeid in self._cache_handle_ids:
            return CacheHandle.parse(value)
        return value

    # BitPackedBuffer.read_unaligned_bytes returns a str of chr(byte) under Python 3
    # (s2protocol/decoders.py), which struct.unpack rejects and which mangles FourCCs.
    def _unaligned(self, count: int) -> bytes:
        return self._buffer.read_unaligned_bytes(count).encode('latin1')

    def _fourcc(self):
        return FourCC.from_raw(self._unaligned(4))

    def _real32(self):
        return struct.unpack('>f', self._unaligned(4))[0]

    def _real64(self):
        return struct.unpack('>d', self._unaligned(8))[0]


def _table(definitions: dict) -> list:
    table = [None] * (max(definitions) + 1)
    for type_id, definition in definitions.items():
        table[type_id] = definition
    return table


_TABLES = {build: _table(definitions) for build, definitions in PROTOCOL_TYPES.items()}
_CACHE_HANDLE_IDS = {
    build: frozenset(tid for tid, name in TYPE_NAMES[build].items() if name == CACHE_HANDLE_TYPE)
    for build in PROTOCOL_TYPES
}


def supported_builds() -> List[int]:
    """BSN builds a schema can be selected for, aliases included."""
    return sorted({*PROTOCOL_ROOTS, *PROTOCOL_ALIASES})


def _decode_traced(decoder, types, type_id, path, depth, ranges, build):
    kind, args = types[type_id]
    if kind == '_struct' and depth < TRACE_DEPTH:
        result = {}
        for name, child, _tag in args[0]:
            child_path = f'{path}.{name}' if path else name
            start = decoder.used_bits()
            ranges[child_path] = (start, 0)  # placeholder: keeps parents before their children
            result[name] = _decode_traced(decoder, types, child, child_path, depth + 1, ranges, build)
            ranges[child_path] = (start, decoder.used_bits() - start)
        return result
    start = decoder.used_bits()
    try:
        return decoder.instance(type_id)
    except _DECODE_ERRORS as error:
        raise BattleLobbyDecodeError(
            f'schema {build}: {path or "<root>"} (from bit {start}) does not decode: {error!r}'
        ) from error


def _decode_with(content: bytes, build: int) -> BattleLobby:
    decoder = _Decoder(content, _TABLES[build], _CACHE_HANDLE_IDS[build])
    ranges: Dict[str, Tuple[int, int]] = {}
    value = _decode_traced(decoder, PROTOCOL_TYPES[build], PROTOCOL_ROOTS[build], '', 0, ranges, build)
    padding = len(content) * 8 - decoder.used_bits()
    if not 0 <= padding < 8:
        raise BattleLobbyDecodeError(f'schema {build}: {padding // 8} bytes left after the root')
    # Bits are consumed from each byte's low end, so the padding is the last byte's top bits.
    if padding and content[-1] >> (8 - padding):
        raise BattleLobbyDecodeError(f'schema {build}: the {padding} padding bits are not zero')
    return BattleLobby(schema=build, value=value, field_ranges=ranges, padding_bits=padding, raw=bytes(content))


def decode_battle_lobby(content: bytes, protocol_build: Optional[int] = None) -> BattleLobby:
    """Decode the member, selecting the schema that fits.

    `protocol_build` (a BSN build, alias or not) skips the search. Without it every
    distinct schema is tried; one fitting is required, more than one is an error,
    since nothing would say which reading is right.
    """
    if protocol_build is not None:
        build = PROTOCOL_ALIASES.get(protocol_build, protocol_build)
        if build not in PROTOCOL_ROOTS:
            raise BattleLobbyDecodeError(
                f'No battle lobby schema for BSN build {protocol_build} (known: {supported_builds()})')
        return _decode_with(content, build)

    decoded, failures = [], []
    for build in sorted(PROTOCOL_ROOTS):
        try:
            decoded.append(_decode_with(content, build))
        except BattleLobbyDecodeError as error:
            failures.append(str(error))
    if len(decoded) == 1:
        return decoded[0]
    if decoded:
        raise BattleLobbyDecodeError(f'Ambiguous: schemas {[d.schema for d in decoded]} all fit')
    raise BattleLobbyDecodeError('No schema fits: ' + '; '.join(failures))


def client_identities(lobby: BattleLobby) -> List[ReplayBattlePlayer]:
    """Toon name, BattleTag, toon handle, player scope and client id of every ClientInfo."""
    result = []
    for index, client in enumerate(lobby.clients):
        try:
            nickname = client['m_accountNickname']
            handle = client['m_toonHandle']
            result.append(ReplayBattlePlayer(
                toon_name=client['m_toonName']['m_name'].decode('utf-8'),
                battle_tag=nickname.decode('utf-8') if nickname is not None else None,
                player_scope=client['m_playerScope'],
                client_id=client['m_clientId'],
                # The handle's m_programId does not hold 'S2' here (see the README), so
                # the participant-handle form is built from region, realm and id.
                toon_handle=f"{handle['m_region']}-S2-{handle['m_realm']}-{handle['m_id']}",
            ))
        except (KeyError, TypeError, AttributeError, UnicodeDecodeError) as error:
            raise BattleLobbyDecodeError(f'm_clientInfoList[{index}] has no readable identity: {error!r}') from error
    return result


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def json_value(value) -> Any:
    """A JSON-ready copy of a decoded value.

    Readable bytes become text and other bytes `{"base64": ...}`; a FourCC becomes
    its text when it has one, else its integer value; a cache handle becomes
    `{"purpose", "region", "hash", "url"}`.
    """
    if isinstance(value, CacheHandle):
        return {'purpose': value.purpose, 'region': value.region, 'hash': value.hash, 'url': value.url}
    if isinstance(value, FourCC):
        return value.text if value.text is not None else int(value)
    if isinstance(value, (bytes, bytearray)):
        try:
            text = value.decode('utf-8')
        except UnicodeDecodeError:
            text = None
        if text is not None and text.isprintable():
            return text
        return {'base64': base64.b64encode(value).decode('ascii')}
    if isinstance(value, dict):
        return {key: json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    return value


def to_json(lobby: Optional[BattleLobby], *, metadata: bool = False) -> Optional[dict]:
    """The CLI's `battlelobby` section; with `metadata`, `{data, metadata}`."""
    if lobby is None:
        return None
    data = json_value(lobby.value)
    if not metadata:
        return data
    return {
        'data': data,
        'metadata': {
            'schema': lobby.schema,
            'length_bytes': len(lobby.raw),
            'field_ranges': {
                path: {'offset_bits': offset, 'length_bits': length}
                for path, (offset, length) in lobby.field_ranges.items()
            },
            'padding_bits': lobby.padding_bits,
            'raw_hex': lobby.raw.hex(),
        },
    }
