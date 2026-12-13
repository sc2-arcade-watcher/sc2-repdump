#!/usr/bin/python3

import sys
import os
import json
import dataclasses
import argparse
from enum import Enum
from typing import List, Optional
from s2repdump.proc import setup_logger, log
from s2repdump.meta import s2repdump_version, s2protocol_version
from s2repdump.parser import parse_replay, rebuild_sc2banks
from s2repdump import battlelobby


class EDataSection(str, Enum):
    # --- RAW
    R_ATTRIBUTES = 'r_attributes'
    R_HEADER = 'r_header'
    R_DETAILS = 'r_details'
    R_INITDATA = 'r_initdata'
    R_TRACKER = 'r_tracker'
    R_GAME = 'r_game'
    R_MESSAGE = 'r_message'
    # --- STRUCTURED
    HEADER = 'header'
    INFO = 'info'
    LOBBY = 'lobby'
    BATTLELOBBY = 'battlelobby'
    PLAYERS = 'players'
    CHAT = 'chat'
    BANKS = 'banks'
    SC2BANKS = 'sc2banks'
    ATTRIBUTES = 'attributes'
    FINGERPRINT = 'fingerprint'


RAW_SECTIONS = frozenset({
    EDataSection.R_ATTRIBUTES,
    EDataSection.R_HEADER,
    EDataSection.R_DETAILS,
    EDataSection.R_INITDATA,
    EDataSection.R_TRACKER,
    EDataSection.R_GAME,
    EDataSection.R_MESSAGE,
})

STRUCTURED_SECTIONS = frozenset({
    EDataSection.HEADER,
    EDataSection.INFO,
    EDataSection.LOBBY,
    EDataSection.BATTLELOBBY,
    EDataSection.PLAYERS,
    EDataSection.CHAT,
    EDataSection.BANKS,
    EDataSection.SC2BANKS,
    EDataSection.ATTRIBUTES,
    EDataSection.FINGERPRINT,
})

ALL_SECTIONS = RAW_SECTIONS | STRUCTURED_SECTIONS

# `-d all`: every section. Not an EDataSection member, so it never reaches dump().
ALL = 'all'


def append_prop(data: List, val, key_path: str = ''):
    if dataclasses.is_dataclass(val) and not isinstance(val, type):
        for f in dataclasses.fields(val):
            append_prop(data, getattr(val, f.name), f'{key_path}.{f.name}'.lstrip('.'))
    elif isinstance(val, dict):
        for k, v in val.items():
            append_prop(data, v, f'{key_path}.{k}'.lstrip('.'))
    elif isinstance(val, list):
        if len(val) == 0:
            append_prop(data, None, f'{key_path}[]')
        for i, x in enumerate(val):
            append_prop(data, x, f'{key_path}[{i}]')
    else:
        r = None
        if isinstance(val, (int, str, bool)):
            r = val
        elif val is not None:
            r = str(val)
        data.append([key_path, r])
        return r


def dumper(obj):
    if hasattr(obj, 'toJSON'):
        return obj.toJSON()
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    if isinstance(obj, (bytes, bytearray)):
        return obj.decode('utf8', 'ignore')
    else:
        return obj.__dict__


def dump(args):
    def jdump(obj, name: Optional[str] = None, compact: Optional[bool] = None):
        if compact is None:
            compact = args.json_compact
        return json.dumps(
            obj,
            default=dumper,
            indent=None if compact else '\t',
            separators=(',', ':') if compact else (',', ': '),
        )

    result = parse_replay(args.replay_file, strict=args.strict)
    s2rep = result._s2rep
    sections = {}

    if EDataSection.INFO in args.decode:
        sections['info'] = result.info

    if EDataSection.LOBBY in args.decode:
        sections['lobby'] = result.lobby

    if EDataSection.BATTLELOBBY in args.decode:
        sections['battlelobby'] = battlelobby.to_json(result.battle_lobby, metadata=args.metadata)

    if EDataSection.PLAYERS in args.decode:
        sections['players'] = result.players

    if EDataSection.CHAT in args.decode:
        sections['chat'] = result.chat

    if EDataSection.BANKS in args.decode:
        sections['banks'] = result.banks

    if EDataSection.SC2BANKS in args.decode:
        sections['sc2banks'] = rebuild_sc2banks(s2rep, args.sc2bank_compact)

    if EDataSection.ATTRIBUTES in args.decode:
        sections['attributes'] = result.attributes

    if EDataSection.FINGERPRINT in args.decode:
        sections['fingerprint'] = result.fingerprint

    if len(sections) == 0:
        log.info('No sections to dump')
    else:
        print(jdump(sections))

    if EDataSection.R_ATTRIBUTES in args.decode:
        game_attributes = s2rep.decode_game_attributes()
        print(jdump(game_attributes))

    if EDataSection.R_HEADER in args.decode:
        print(jdump(s2rep.header))

    if EDataSection.R_DETAILS in args.decode:
        print(jdump(s2rep.details))

    if EDataSection.R_INITDATA in args.decode:
        print(jdump(s2rep.init_data))

    if EDataSection.R_TRACKER in args.decode:
        for x in s2rep.decode_tracker_events():
            print(jdump(x))

    if EDataSection.R_GAME in args.decode:
        for x in s2rep.decode_game_events():
            print(jdump(x))

    if EDataSection.R_MESSAGE in args.decode:
        for x in s2rep.decode_message_events():
            print(jdump(x))


def build_parser() -> argparse.ArgumentParser:
    prog_version = ('%s (s2protocol %s)' % (s2repdump_version(), s2protocol_version()))
    data_sections = [s.value for s in EDataSection] + [ALL]
    parser = argparse.ArgumentParser(
        prog='s2repdump',
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument('replay_file', help='.SC2Replay file to load')

    comg = parser.add_argument_group('common')
    comg.add_argument('-v', '--verbose', help='verbose log; stacks up to 2', action='count', default=0)
    comg.add_argument('-q', '--quiet', action='store_true')
    comg.add_argument('-V', '--version', action='version', version='%(prog)s ' + prog_version)
    comg.add_argument('-J', '--json-compact', help='output data as compact JSON', action='store_true')
    comg.add_argument('--metadata', help='include available decode diagnostics in output', action='store_true')
    comg.add_argument('--strict', help='fail instead of falling back: on a replay build with no protocol module, and on a battle lobby record that does not decode', action='store_true')

    comg = parser.add_argument_group('actions')
    comg.add_argument('-d', '--decode', type=str, action='extend', default=[], help=f'decode and output specified data section; "{ALL}" selects every section', choices=data_sections, nargs='+')
    comg.add_argument('--sc2bank-compact', help='output sc2bank as compact XML', action='store_true')
    return parser


def resolve_sections(decode: List[str]) -> List[EDataSection]:
    """Map `-d` values to sections: none means info, and `all` means every section."""
    if not decode:
        return [EDataSection.INFO]
    if ALL in decode:
        return sorted(ALL_SECTIONS)
    return [EDataSection(x) for x in decode]


def main():
    args = build_parser().parse_args()
    args.decode = resolve_sections(args.decode)
    args.verbose = min(args.verbose, 2)

    setup_logger(args.verbose, args.quiet)

    try:
        dump(args)
    except:
        log.critical('Unexpected error occured', exc_info=sys.exc_info)
        sys.exit(1)


if __name__ == '__main__':
    main()
