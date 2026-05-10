#!/usr/bin/python3

import sys
import os
import json
import argparse
from enum import Enum
from typing import List, Optional
from s2repdump.proc import setup_logger, log
from s2repdump.utils import enum
from s2repdump.meta import s2repdump_version, s2protocol_version
from s2repdump.reader import load_replay
from s2repdump.types import S2Replay, MapInfo, GameParticipantsList, EPlayerControl, ReplayInfo, GameParticipant, EObserve, GameBankMeta, EMessageRecipient
from s2repdump.bank import GameBankStorage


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
    PLAYERS = 'players'
    CHAT = 'chat'
    BANKS = 'banks'
    SC2BANKS = 'sc2banks'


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
    EDataSection.PLAYERS,
    EDataSection.CHAT,
    EDataSection.BANKS,
    EDataSection.SC2BANKS,
})

ALL_SECTIONS = RAW_SECTIONS | STRUCTURED_SECTIONS


def append_prop(data: List, val, key_path: str = ''):
    if hasattr(val, 'props'):
        for sub_key in val.props:
            append_prop(data, val[sub_key], f'{key_path}.{sub_key}'.lstrip('.'))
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


def extract_players(s2rep) -> list:
    hdkeys = GameParticipant.props
    results = []
    for x in s2rep.participants:
        results.append({name: x[name] for name in hdkeys})
    return results


def extract_chat(s2rep) -> list:
    results = []
    for ev in s2rep.decode_message_events():
        if ev['_event'] != 'NNet.Game.SChatMessage':
            continue

        if '_userid' in ev:
            participant = s2rep.participants.get_player_by_uid(ev['_userid']['m_userId'])
        elif '_playerid' in ev:
            participant = s2rep.participants.get_player_by_pid(ev['_playerid']['m_playerId'])
        else:
            raise Exception('couldn\'t determine user')

        secs = ev['_gameloop'] / 16
        msg = ev['m_string'].decode('utf8', 'replace')

        results.append({
            'gameloop': ev['_gameloop'],
            'time': '%d:%02d:%02d' % (secs / 3600, secs % 3600 / 60, secs % 60),
            'uid': participant.uid,
            'recipient': EMessageRecipient[ev['m_recipient']].lower(),
            'message': msg,
        })
    return results


def rebuild_sc2banks(s2rep, compact: bool) -> list:
    results = []
    for gbmeta in s2rep.banks:
        pname = gbmeta.player.name
        if gbmeta.player.handle:
            pname += ' [%s]' % (gbmeta.player.handle)
        log.info(f'Rebuilding "{gbmeta.name}.SC2Bank" for player {pname} ..')
        bank_store = GameBankStorage()
        bank_store.rebuild_from_meta(gbmeta)

        expected_signature = bank_store.signature()
        computed_signature = bank_store.compute_signature(s2rep.info.map_info.author_handle, gbmeta.player.handle)
        if expected_signature is not None and expected_signature != computed_signature:
            log.warning(
                'Signature missmatch for player: %s bank: %s! expected: %s computed: %s',
                pname,
                bank_store.name,
                expected_signature,
                computed_signature
            )

        results.append({
            'uid': gbmeta.player.uid,
            'name': bank_store.name,
            'expected_signature': expected_signature,
            'computed_signature': computed_signature,
            'filename': bank_store.filename(s2rep.info.map_info.author_handle, gbmeta.player.handle),
            'content': bank_store.tostring(not compact),
        })
    return results


def dumper(obj):
    if hasattr(obj, 'toJSON'):
        return obj.toJSON()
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

    s2rep = load_replay(args.replay_file, args, strict=args.strict)
    sections = {}

    if hasattr(s2rep, 'info'):
        sections['info'] = s2rep.info

    if hasattr(s2rep, 'lobby'):
        sections['lobby'] = s2rep.lobby

    if EDataSection.PLAYERS in args.decode:
        sections['players'] = extract_players(s2rep)

    if EDataSection.CHAT in args.decode:
        sections['chat'] = extract_chat(s2rep)

    if EDataSection.BANKS in args.decode:
        sections['banks'] = s2rep.banks

    if EDataSection.SC2BANKS in args.decode:
        sections['sc2banks'] = rebuild_sc2banks(s2rep, args.sc2bank_compact)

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


def main():
    prog_version = ('%s (s2protocol %s)' % (s2repdump_version(), s2protocol_version()))
    data_sections = [s.value for s in EDataSection]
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
    # comg.add_argument('-f', '--force', action='store_true', help='force certain operations that otherwise would\'ve been aborted - such overwriting existing files')
    comg.add_argument('--strict', help='do not try to decode replays if there\'s not matching protocol', action='store_true')

    comg = parser.add_argument_group('actions')
    comg.add_argument('-d', '--decode', type=str, action='extend', default=[], help='decode and output specified data section', choices=data_sections, nargs='+')
    comg.add_argument('--sc2bank-compact', help='output sc2bank as compact XML', action='store_true')

    args = parser.parse_args()
    if len(args.decode) == 0:
        args.decode = [EDataSection.INFO]
    if 'all' in args.decode:
        args.decode = ALL_SECTIONS
    args.verbose = min(args.verbose, 2)

    setup_logger(args.verbose, args.quiet)

    try:
        dump(args)
    except:
        log.critical('Unexpected error occured', exc_info=sys.exc_info)
        sys.exit(1)


if __name__ == '__main__':
    main()
