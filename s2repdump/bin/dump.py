#!/usr/bin/python3

import sys
import os
import json
import argparse
import logging
from typing import List
from tabulate import tabulate
from s2repdump.proc import setup_logger
from s2repdump.utils import enum
from s2repdump.meta import S2REPDUMP_VERSION
from s2repdump.reader import load_replay
from s2repdump.types import S2Replay, MapInfo, GameParticipantsList, EPlayerControl, ReplayInfo, GameParticipant, PlayerColor, EObserve, GameBankMeta, EMessageRecipient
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
    s2rep = load_replay(args.replay_file, args, strict=args.strict)
    sections = {}

    if 'header' in args.decode:
        if args.json:
            sections['header'] = s2rep.header
        else:
            data = []
            append_prop(data, s2rep.header)

            print("\n## REPLAY HEADER\n")
            print(tabulate(data, tablefmt='github'))
            print()

    if 'info' in args.decode:
        if args.json:
            sections['info'] = s2rep.info
        else:
            data = []
            append_prop(data, s2rep.info)

            print("\n## REPLAY INFO\n")
            print(tabulate(data, tablefmt='github'))
            print()

    if 'lobby' in args.decode:
        if args.json:
            sections['lobby'] = s2rep.lobby
        else:
            data = []
            append_prop(data, s2rep.lobby)

            print("\n## REPLAY LOBBY\n")
            print(tabulate(data, tablefmt='github'))
            print()

    if 'players' in args.decode:
        hdkeys = GameParticipant.props

        data = []
        for x in s2rep.participants:
            data.append([x[key] for key in hdkeys])

        if args.json:
            sections['players'] = []
            for row in data:
                item = {}
                for [col, name] in enumerate(hdkeys):
                    item[name] = row[col]
                sections['players'].append(item)
        else:
            print("\n## PLAYERS\n")
            print(tabulate(data, headers=hdkeys, tablefmt='github'))
            print()


    if 'chat' in args.decode and s2rep.messageevents:
        sections['chat'] = []
        if not args.json:
            print("\n## CHATLOG\n")
        for ev in s2rep.messageevents:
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

            if args.json:
                sections['chat'].append({
                    'gameloop': ev['_gameloop'],
                    'uid': participant.uid,
                    'recipient': EMessageRecipient[ev['m_recipient']].lower(),
                    'message': msg,
                })
            else:
                print('%s | %06s | %-s: %s' % (
                    '%d:%02d:%02d' % (secs / 3600, secs % 3600 / 60, secs % 60),
                    EMessageRecipient[ev['m_recipient']],
                    participant.name,
                    msg
                ))
        if not args.json:
            print()


    if 'banks' in args.decode:
        if args.json:
            sections['banks'] = s2rep.banks
        else:
            hdkeys = ['idx', 'player'] + GameBankMeta.props
            data = []
            for i, cbank in enumerate(s2rep.banks):
                data.append([
                    i,
                    cbank.player.name,
                ] + [cbank[key] for key in GameBankMeta.props])
            print("\n## BANKS\n")
            print(tabulate(data, headers=hdkeys, tablefmt='github'))
            print()


    if 'sc2banks' in args.decode:
        if args.json:
            sections['sc2banks'] = []

        if not args.json and not args.force and os.path.isdir(args.out) and len(os.listdir(args.out)) > 0:
            logging.error('Specified output directory "%s" already exists and is not empty, aborting..' % (args.out))
        else:
            for gbmeta in s2rep.banks:
                pname = '%s' % (gbmeta.player.name)
                if gbmeta.player.handle:
                    pname += ' [%s]' % (gbmeta.player.handle)
                logging.info(f'Rebuilding "{gbmeta.name}.SC2Bank" for player {pname} ..')
                bank_store = GameBankStorage()
                bank_store.rebuild_from_meta(gbmeta)

                expected_signature = bank_store.signature()
                computed_signature = bank_store.compute_signature(s2rep.info.map_info.author_handle, gbmeta.player.handle)
                if expected_signature is not None and expected_signature != computed_signature:
                    logging.warning(
                        'Signature missmatch for player: %s bank: %s! expected: %s computed: %s',
                        pname,
                        bank_store.name,
                        expected_signature,
                        computed_signature
                    )

                if args.json:
                    sections['sc2banks'].append({
                        'uid': gbmeta.player.uid,
                        'name': bank_store.name,
                        'expected_signature': expected_signature,
                        'computed_signature': computed_signature,
                        'filename': bank_store.filename(s2rep.info.map_info.author_handle, gbmeta.player.handle),
                        'content': bank_store.tostring(not args.sc2bank_compact),
                    })
                else:
                    filename = bank_store.write_sc2bank(args.out, True, s2rep.info.map_info.author_handle, gbmeta.player.handle)
                    logging.debug(f'File saved at "{filename}"')

    if args.json:
        def dumper(obj):
            if hasattr(obj, 'toJSON'):
                return obj.toJSON()
            if isinstance(obj, bytes):
                return obj.decode('utf8', 'ignore')
            else:
                return obj.__dict__
        print(json.dumps(
            sections,
            default=dumper,
            indent=None if args.json_compact else '\t',
            separators=(',', ':') if args.json_compact else (',', ': ')
        ))


def main():
    prog_version = ('%s (s2protocol %s)' % (S2REPDUMP_VERSION, s2protocol_version()))
    data_sections = ['all', 'header', 'info', 'players', 'chat', 'banks', 'sc2banks']
    parser = argparse.ArgumentParser(
        prog='s2repdump',
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument('replay_file', help='.SC2Replay file to load')

    comg = parser.add_argument_group('common')
    comg.add_argument('-v', '--verbose', help='verbose logging; stacks up to 3', action='count', default=0)
    comg.add_argument('-q', '--quiet', action='store_true')
    comg.add_argument('-V', '--version', action='version', version='%(prog)s ' + prog_version)
    comg.add_argument('-j', '--json', help='output data as JSON', action='store_true')
    comg.add_argument('-J', '--json-compact', help='output data as compact JSON', action='store_true')
    comg.add_argument('-O', '--out', help='output directory', type=str, default='./out')
    comg.add_argument('-f', '--force', action='store_true', help='force certain operations that otherwise would\'ve been aborted - such overwriting existing files')
    comg.add_argument('--strict', help='do not try to decode replays if there\'s not matching protocol', action='store_true')

    comg = parser.add_argument_group('actions')
    comg.add_argument('-d', '--decode', type=str, action='append', default=list(), help='decode and output specified data section')
    comg.add_argument('--sc2bank-compact', help='output sc2bank as compact XML', action='store_true')

    args = parser.parse_args()
    if args.json_compact:
        args.json = True
    if len(args.decode) == 0:
        args.decode = ['header', 'info', 'players']
    if 'all' in args.decode:
        args.decode = data_sections
    args.verbose = min(args.verbose, 3)

    setup_logger()
    logging.getLogger().setLevel(
        [logging.WARN, logging.INFO, logging.DEBUG, logging.NOTSET][args.verbose]
    )
    if args.quiet:
        logging.getLogger().setLevel(logging.CRITICAL)

    try:
        dump(args)
    except:
        logging.critical('Unexpected error occured', exc_info=sys.exc_info)
        sys.exit(1)


if __name__ == '__main__':
    main()
