#!/usr/bin/python3

import sys
import os
import json
import argparse
from typing import List, Optional
from s2repdump.proc import setup_logger, log
from s2repdump.utils import enum
from s2repdump.meta import S2REPDUMP_VERSION
from s2repdump.reader import load_replay
from s2repdump.types import S2Replay, MapInfo, GameParticipantsList, EPlayerControl, ReplayInfo, GameParticipant, EObserve, GameBankMeta, EMessageRecipient
from s2repdump.bank import GameBankStorage


def s2protocol_version():
    import s2protocol.build
    return s2protocol.build.game_version()


# @enum
# class EReplaySection:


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


def dump(args):
    def dumper(obj):
        if hasattr(obj, 'toJSON'):
            return obj.toJSON()
        if isinstance(obj, (bytes, int)):
            return obj.decode('utf8', 'ignore')
        else:
            return obj.__dict__

    def jdump(obj, compact: Optional[bool] = None):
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

    if 'r_attributes' in args.decode:
        game_attributes = s2rep.decode_game_attributes()
        print(jdump(game_attributes))

    if 'r_header' in args.decode:
        print(jdump(s2rep.header))

    if 'r_details' in args.decode:
        print(jdump(s2rep.details))

    if 'r_initdata' in args.decode:
        print(jdump(s2rep.init_data))

    if 'r_tracker' in args.decode:
        for x in s2rep.decode_tracker_events():
            print(jdump(x))

    if 'r_game' in args.decode:
        for x in s2rep.decode_game_events():
            print(jdump(x))

    if 'r_message' in args.decode:
        for x in s2rep.decode_message_events():
            print(jdump(x))

    if hasattr(s2rep, 'info'):
        sections['info'] = s2rep.info

    if hasattr(s2rep, 'lobby'):
        sections['lobby'] = s2rep.lobby

    if 'players' in args.decode:
        hdkeys = GameParticipant.props

        data = []
        for x in s2rep.participants:
            data.append([x[key] for key in hdkeys])

        sections['players'] = []
        for row in data:
            item = {}
            for [col, name] in enumerate(hdkeys):
                item[name] = row[col]
            sections['players'].append(item)


    if 'chat' in args.decode:
        messageevents = s2rep.decode_message_events()
        sections['chat'] = []
        for ev in messageevents:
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

            sections['chat'].append({
                'gameloop': ev['_gameloop'],
                'time': '%d:%02d:%02d' % (secs / 3600, secs % 3600 / 60, secs % 60),
                'uid': participant.uid,
                'recipient': EMessageRecipient[ev['m_recipient']].lower(),
                'message': msg,
            })


    if 'banks' in args.decode:
        sections['banks'] = s2rep.banks

    if 'sc2banks' in args.decode:
        sections['sc2banks'] = []

        for gbmeta in s2rep.banks:
            pname = '%s' % (gbmeta.player.name)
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

            sections['sc2banks'].append({
                'uid': gbmeta.player.uid,
                'name': bank_store.name,
                'expected_signature': expected_signature,
                'computed_signature': computed_signature,
                'filename': bank_store.filename(s2rep.info.map_info.author_handle, gbmeta.player.handle),
                'content': bank_store.tostring(not args.sc2bank_compact),
            })

    print(jdump(sections))


def main():
    prog_version = ('%s (s2protocol %s)' % (S2REPDUMP_VERSION, s2protocol_version()))
    data_sections = [
        # --- RAW
        'r_attributes',
        'r_header',
        'r_details',
        'r_initdata',
        'r_tracker',
        'r_game',
        'r_message',
        # --- STRUCTURED
        'header',
        'info',
        'lobby',
        'players',
        'chat',
        'banks',
        'sc2banks',
    ]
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
        args.decode = [
            'info',
        ]
    if 'all' in args.decode:
        args.decode = data_sections
    args.verbose = min(args.verbose, 2)

    setup_logger(args.verbose, args.quiet)

    try:
        dump(args)
    except:
        log.critical('Unexpected error occured', exc_info=sys.exc_info)
        sys.exit(1)


if __name__ == '__main__':
    main()
