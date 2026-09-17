import os
import sys
import re
import datetime
from typing import List, Optional, Tuple, Union
from collections import OrderedDict
from more_itertools import peekable
from binascii import b2a_hex, hexlify
from mpyq import MPQArchive
from s2protocol import versions, decoders
from s2repdump import protocols as legacy_protocols
from s2repdump.proc import log
from s2repdump.types import EGameRegion, EGameResult, ReplayBattleHandles, ReplayBattleLobby, ReplayBattlePlayer, S2Replay, MapInfo, EPlayerControl, ReplayInfo, GameParticipant, EObserve, GameBankMeta, ProtoFeatures

# Alias table lives in `s2repdump.protocols.ALIASES` (builds whose spec duplicates an
# older build's); it is consulted before any module lookup, not only on failure.

# Upstream's regenerated modules for builds < 24944 lack a player-id typeid and cannot
# decode game events; the vendored originals under `s2repdump.protocols` can. Above that,
# upstream is authoritative and the vendored set only fills builds it does not ship.
LEGACY_PROTO_MAX_BUILD = 24944


def _all_proto_builds() -> List[int]:
    upstream = [int(re.sub(r'^protocol([0-9]+)\.py$', '\\1', x)) for x in versions.list_all()]
    return sorted(set(upstream) | set(legacy_protocols.list_builds()))


def load_protocol(build: int):
    build = legacy_protocols.resolve(build)
    order = (legacy_protocols, versions) if build < LEGACY_PROTO_MAX_BUILD else (versions, legacy_protocols)
    for source in order:
        try:
            return source.build(build)
        except ImportError:
            continue
    raise ImportError(f'No module named protocol{build:05d}')


def find_player(participants: List[GameParticipant], features: ProtoFeatures, puid=None, uid=None, pid=None, slot_id=None) -> Optional[GameParticipant]:
    if puid is not None:
        if features.user_id_driven:
            uid = puid
        else:
            pid = puid

    try:
        if uid is not None:
            return next(p for p in participants if p.uid == uid)
        elif pid is not None:
            return next(p for p in participants if p.pid == pid)
        elif slot_id is not None:
            return next(p for p in participants if p.working_slot == slot_id)
        else:
            raise ValueError('No lookup key provided')
    except StopIteration:
        return None


def find_player_by_uid(participants: List[GameParticipant], uid: int) -> GameParticipant:
    return next(p for p in participants if p.uid == uid)


def find_player_by_pid(participants: List[GameParticipant], pid: int) -> GameParticipant:
    return next(p for p in participants if p.pid == pid)


def load_replay(filename, strict=False) -> S2Replay:
    s2rep = S2Replay()

    # listfile didn't exist in very old builds, such as 1.1.3.16939
    # when it's not present mpyq lib throws:
    # > NotImplementedError: Encryption is not supported yet
    archive = MPQArchive(filename, listfile=False)

    def read_archive_contents(name: Union[str, list, tuple]) -> Optional[bytes]:
        items = name if isinstance(name, (list, tuple)) else [name]
        for currn in items:
            content = archive.read_file(currn)
            if content:
                break
        if not content:
            log.warn('MPQ missing file: "%s"', name)
        return content

    def must_read_archive_contents(name: Union[str, list, tuple]):
        content = read_archive_contents(name)
        if not content:
            log.critical('MPQ missing required file: "%s"', name)
            sys.exit(1)
        return content

    files_content = read_archive_contents('(listfile)')
    if not files_content:
        files_content = b''

    archive.files = tuple(files_content.decode().splitlines())

    log.debug('files %s', (archive.files))

    content = archive.header['user_data_header']['content']
    try:
        s2rep.header = versions.latest().decode_replay_header(content)
        s2rep.proto_build = s2rep.header['m_version']['m_baseBuild']
        log.info('Protocol build %d' % (s2rep.proto_build))
    except decoders.CorruptedError as e:
        log.error('header: CorruptedError %s', str(e))
        log.debug('header: CorruptedError', exc_info=e)
        raise

    # >= 24764 (after HotS came out)
    # in WoL observers weren't seperated from players and working slot concept didn't exist
    s2rep.features.user_id_driven = s2rep.proto_build >= 24764
    s2rep.features.working_slots = s2rep.proto_build >= 24764

    # https://liquipedia.net/starcraft2/Patch_2.0.4
    # tracker section should be present in replays from build 24944
    s2rep.features.tracker_present = s2rep.proto_build >= 25604

    # https://liquipedia.net/starcraft2/Patch_2.0.8
    # SPlayerSetupEvent should be included in the tracker from build 25604
    s2rep.features.tracker_player_pid = s2rep.proto_build >= 25604

    try:
        s2rep.protocol = load_protocol(s2rep.proto_build)
    except ImportError as e:
        log.warn('Unsupported protocol: (%s)' % (str(e)))
        if strict:
            log.critical('Aborting, because of strict mode.')
            sys.exit(1)

        proto_mods = _all_proto_builds()
        tmp = [abs(i - s2rep.proto_build) for i in proto_mods]
        idx = tmp.index(min(tmp))
        # always favorize newer protos in case of up to date replays
        if s2rep.proto_build > 70000 and len(proto_mods) >= (idx + 2):
            idx += 1
        fallbackBuild = proto_mods[idx]
        s2rep.protocol = load_protocol(fallbackBuild)
        log.warn('Attempting to use %s instead' % s2rep.protocol.__name__)

    # read files
    s2rep.details = s2rep.protocol.decode_replay_details(must_read_archive_contents(('replay.details', 'replay.details.backup')))
    try:
        s2rep.init_data = s2rep.protocol.decode_replay_initdata(must_read_archive_contents(('replay.initData', 'replay.initData.backup')))
    except decoders.TruncatedError as e:
        log.warn('initData: TruncatedError %s', str(e))
        log.debug('initData: TruncatedError', exc_info=e)
        s2rep.init_data = None

    def decode_game_attributes():
        content = must_read_archive_contents('replay.attributes.events')
        return s2rep.protocol.decode_replay_attributes_events(content)

    def decode_game_events():
        content = must_read_archive_contents('replay.game.events')
        return peekable(s2rep.protocol.decode_replay_game_events(content))

    def decode_message_events():
        content = read_archive_contents('replay.message.events')
        return peekable(s2rep.protocol.decode_replay_message_events(content) if content else [])

    def decode_tracker_events():
        content = read_archive_contents('replay.tracker.events')
        return peekable(s2rep.protocol.decode_replay_tracker_events(content) if content else [])

    s2rep.decode_game_attributes = decode_game_attributes
    s2rep.decode_game_events = decode_game_events
    s2rep.decode_message_events = decode_message_events
    s2rep.decode_tracker_events = decode_tracker_events

    s2rep.features.tracker_present = 'replay.tracker.events' in archive.files

    battle_lobby_data = read_archive_contents('replay.server.battlelobby')

    s2rep.info = setup_info(s2rep)
    setup_battle_lobby(s2rep, battle_lobby_data)

    if s2rep.init_data:
        s2rep.participants = setup_participants(s2rep)
        if battle_lobby_data is not None:
            match_battle_tags(s2rep, battle_lobby_data)
        s2rep.banks = setup_banks(s2rep)

    return s2rep


def read_region(s2rep: S2Replay):
    region: Optional[int] = None
    try:
        tmp = s2rep.init_data['m_syncLobbyState']['m_gameDescription']['m_mapAuthorName']
        region = int(tmp.decode()[0])
    except (KeyError, UnicodeDecodeError):
        pass
    return region


def parse_resource_handle(region: EGameRegion, x: bytes):
    rcode = str(EGameRegion[region]).lower()
    if region == EGameRegion.CN:
        # baseDepotURL = 'http://%s-s2-depot.necdn.leihuo.netease.com:80/' % rcode
        baseDepotURL = 'https://%s-s2-depot.necdn.leihuo.netease.com/' % rcode
    else:
        # baseDepotURL = 'http://%s-s2-depot.classic.blizzard.com:80/' % rcode
        baseDepotURL = 'https://%s-s2-depot.classic.blizzard.com/' % rcode
    return ''.join((
        baseDepotURL,
        b2a_hex(x[8:]).decode(),
        '.',
        x[0:4].decode(),
        # b2a_hex(x[0:4]).decode()
    ))


def setup_battle_players(s2rep: S2Replay, content: Optional[bytes]):
    # Struct Battlenet::Client::S2GameDefines::ClientInfo // size = 24
    # {
    #  m_clientId = // User  name =  underlyingType = 1017 underlyingName = Battlenet::S2Game::ClientId
    #  m_playerScope = // User  name =  underlyingType = 145 underlyingName = Battlenet::Attribute::Scope::Enum
    #  m_toonHandle = // User  name =  underlyingType = 853 underlyingName = Battlenet::Toon::Handle
    #  m_toonName = // User  name =  underlyingType = 1018 underlyingName = Battlenet::Toon::FullName
    #  m_talkerInfo = // User  name =  underlyingType = 1019 underlyingName = Battlenet::Client::ComSat::TalkerInfo
    #  m_talkerNetworkId = // User  name =  underlyingType = 1020 underlyingName = Battlenet::ComSat::TalkerNetworkId
    #  m_voiceSessionId = // User  name =  underlyingType = 1021 underlyingName = Battlenet::ComSat::SessionId
    #  m_profileAddress = // User  name =  underlyingType = 859 underlyingName = Battlenet::Profile::RecordAddress
    #  m_relevantPermissions = // User  name =  underlyingType = 1022 underlyingName = Battlenet::Permission::HandleList
    #  m_rating =  Optional  // name =  underlyingType = 1023 underlyingName =
    #  m_clanTag =  Optional  // name =  underlyingType = 1024 underlyingName =
    #  m_clanLogo =  Optional  // name =  underlyingType = 1025 underlyingName =
    #  m_highestLeague =  Optional  // name =  underlyingType = 1026 underlyingName =
    #  m_clientBuildVersion =  Optional  // name =  underlyingType = 1027 underlyingName =
    #  m_resourceAccess = // User  name =  underlyingType = 1028 underlyingName = Battlenet::S2Map::ResourceAccessListBits
    #  m_sharedPlayerInfo = // User  name =  underlyingType = 1029 underlyingName = Battlenet::S2Game::SharedPlayerInfo
    #  m_accountNickname =  Optional  // name =  underlyingType = 1030 underlyingName =
    #  m_scaledRating =  Optional  // name =  underlyingType = 1031 underlyingName =
    #  m_trophyDefinitionId =  Optional  // name =  underlyingType = 1032 underlyingName =
    #  m_gameLeague =  Optional  // name =  underlyingType = 1033 underlyingName =
    #  m_terranLeague =  Optional  // name =  underlyingType = 1034 underlyingName =
    #  m_protossLeague =  Optional  // name =  underlyingType = 1035 underlyingName =
    #  m_zergLeague =  Optional  // name =  underlyingType = 1036 underlyingName =
    #  m_randomLeague =  Optional  // name =  underlyingType = 1037 underlyingName =
    # }

    battle_players: List[ReplayBattlePlayer] = []

    # look for m_profileAddress (always contains CAFEBABE magic)
    raw_battle_players = re.finditer(rb'\xCA\xFE\xBA\xBE', content)
    for tmpdata in raw_battle_players:
        # offset = tmpdata.start() - (tmpdata.start() % 16)
        offset = tmpdata.start()
        data = content[offset-64:offset+180]

        if os.environ.get('S2REP_DEBUG') == '1':
            log.debug('payload', offset=offset, len=len(data), data=hexlify(data, sep=" ", bytes_per_sep=1).decode('utf-8', 'ignore'))
            sys.stdout.buffer.write(b''.join([b'\xff' for x in range(64)]))
            sys.stdout.buffer.write(data)
            # print(hexlify(data, sep=" ", bytes_per_sep=8).decode('utf-8', 'ignore'))

        matches = []
        for x in re.finditer(rb'(?:[\x00-\x2F])(?P<name>[\x24-\xf0]+#[\d]+)(?:[\x00-\x20])', data, flags=re.IGNORECASE):
            log.debug(x['name'].decode('utf-8'))
            matches.append(x)
        if len(matches) == 0:
            log.debug('No matches found')
            continue
        if len(matches) > 3:
            matches = matches[:3]
        log.debug('matches', matches=matches)
        if len(matches) < 3:
            log.warn('setup_battle_players: expected 3 name matches, got %d — skipping entry' % len(matches))
            continue
        log.debug('end', start=matches[0].start(), end=matches[2].end())

        if matches[0]['name'] != matches[1]['name']:
            log.warn('setup_battle_players: name mismatch %s != %s — skipping entry' % (
                matches[0]['name'], matches[1]['name']))
            continue

        p = ReplayBattlePlayer()
        battle_players.append(p)
        p.toon_name = matches[1]['name'].decode('utf-8')
        p.battle_tag = matches[2]['name'].decode('utf-8')

        # get handle
        handle_data = data[matches[0].end()-1:matches[0].end()+51+5]
        log.debug('handle data', hd=hexlify(handle_data, sep=" ", bytes_per_sep=1).decode('utf-8'))
        # sys.stdout.buffer.write(handle_data)

        # find m_accountNickname (battle_tag)
        # p.battle_tag = re.findall(r'\w{1,16}#\d+', content[offset:].decode('utf-8', 'ignore'), flags=re.UNICODE)[0]

    return battle_players


def match_battle_tags(s2rep: S2Replay, battle_lobby_data: Optional[bytes]):
    battle_players = setup_battle_players(s2rep, battle_lobby_data)
    log.debug('battle_players', battle_players=list(enumerate(map(lambda x: x.__dict__, battle_players))))
    for i, bp in enumerate(battle_players):
        p: GameParticipant = None
        try:
            p = find_player_by_uid(s2rep.participants, i)
        except StopIteration:
            log.warn('Failed to match battle player %s with a participant uid of %d' % (bp.__dict__, i))
            continue
        if p:
            player_name = bp.toon_name.split('#')[0]
            if p.name != player_name:
                log.warn('match_battle_tags: name mismatch participant="%s" battle_lobby="%s" — skipping battle tag' % (p.name, bp.toon_name))
                continue
            p.battle_tag = bp.battle_tag
            p.toon_name = bp.toon_name


def setup_battle_lobby(s2rep: S2Replay, content: Optional[bytes]):
    region = read_region(s2rep)
    lobby = ReplayBattleLobby()

    # WoL replays have no replay.server.battlelobby at all
    raw_resource_handles = list(dict.fromkeys(re.findall(rb'(?:s2mh|s2mv|s2ml|s2ma)\x00.{3}.{32}', content or b'', flags=re.ASCII)))
    header_handles = filter(lambda x: x[0:4].decode() == 's2mh', raw_resource_handles)
    visual_handles = filter(lambda x: x[0:4].decode() == 's2mv', raw_resource_handles)
    localization_handles = filter(lambda x: x[0:4].decode() == 's2ml', raw_resource_handles)
    archive_handles = filter(lambda x: x[0:4].decode() == 's2ma', raw_resource_handles)

    lobby.resource_handles = ReplayBattleHandles()
    lobby.resource_handles.s2mh = [*map(lambda x: parse_resource_handle(region, x), header_handles)]
    lobby.resource_handles.s2mv = [*map(lambda x: parse_resource_handle(region, x), visual_handles)]
    lobby.resource_handles.s2ml = [*map(lambda x: parse_resource_handle(region, x), localization_handles)]
    lobby.resource_handles.s2ma = [*map(lambda x: parse_resource_handle(region, x), archive_handles)]

    s2rep.lobby = lobby

    return lobby


def setup_info(s2rep: S2Replay) -> ReplayInfo:
    info = ReplayInfo()
    info.title = s2rep.details['m_title'].decode('utf8')
    info.client_version = '.'.join([
        str(s2rep.header['m_version']['m_major']),
        str(s2rep.header['m_version']['m_minor']),
        str(s2rep.header['m_version']['m_revision']),
        str(s2rep.header['m_version']['m_build']),
    ])
    info.client_flags = s2rep.header['m_version']['m_flags']
    # absent before HotS; WoL headers carry only m_build
    info.data_build = s2rep.header.get('m_dataBuildNum', s2rep.header['m_version']['m_build'])
    info.base_build = s2rep.header['m_version']['m_baseBuild']
    if 'm_ngdpRootKey' in s2rep.header:
        info.ngdp_root_key = b2a_hex(s2rep.header['m_ngdpRootKey']['m_data']).decode()
    else:
        info.ngdp_root_key = None
    if 'm_replayCompatibilityHash' in s2rep.header:
        info.replay_hash = b2a_hex(s2rep.header['m_replayCompatibilityHash']['m_data']).decode()
    else:
        info.replay_hash = None
    info.region = None
    info.timestamp = int((s2rep.details['m_timeUTC'] / 10000000) - 11644473600)
    info.elapsed_game_loops = s2rep.header['m_elapsedGameLoops']
    game_seconds = round(s2rep.header['m_elapsedGameLoops'] / 16)
    info.game_length = str(datetime.timedelta(seconds=game_seconds))

    info.map_info = MapInfo()
    info.map_info.cache_handles = [*map(
        lambda x: '%s' % (b2a_hex(x[8:]).decode()),
        s2rep.details['m_cacheHandles']
    )]

    if s2rep.init_data:
        # protocol15405 KeyError: 'm_mapAuthorName'
        map_author_name = None
        try:
            map_author_name = s2rep.init_data['m_syncLobbyState']['m_gameDescription']['m_mapAuthorName']
        except KeyError:
            pass

        # 2.0.0.24247 missing proto
        try:
            info.map_info.author_handle = map_author_name.decode() if map_author_name else None
        except UnicodeDecodeError:
            info.map_info.author_handle = None

        if info.map_info.author_handle:
            info.region = int(info.map_info.author_handle[0])

    return info


def setup_participants(s2rep: S2Replay) -> List[GameParticipant]:
    plist: List[GameParticipant] = []

    for key, dp_entry in enumerate(s2rep.details['m_playerList']):
        control = dp_entry['m_control']
        if control == EPlayerControl.OPEN:
            # WoL details can record a human who left as OPEN + observe=1 while keeping
            # their toon, name and result; their pid still owns chat and bank events
            if s2rep.features.working_slots or not dp_entry['m_toon']['m_id']:
                continue
            control = EPlayerControl.HUMAN

        pinfo = GameParticipant()
        plist.append(pinfo)

        pinfo.idx = key + 1

        if control == EPlayerControl.HUMAN:
            if dp_entry['m_toon']['m_region']:
                pinfo.handle = '%d-S2-%d-%d' % (dp_entry['m_toon']['m_region'], dp_entry['m_toon']['m_realm'], dp_entry['m_toon']['m_id'])
            else:
                pinfo.handle = None
        pinfo.ctrl = EPlayerControl[control]
        pinfo.result = EGameResult(dp_entry['m_result'])
        pinfo.team_id = dp_entry['m_teamId']

        if dp_entry['m_name']:
            tmp = dp_entry['m_name'].decode('utf8').split('<sp/>')
            if len(tmp) > 1:
                pinfo.name = tmp[1]
                pinfo.clan = tmp[0].replace('&lt;', '<').replace('&gt;', '>')
            else:
                pinfo.name = tmp[0]

        mcol = dp_entry['m_color']
        pinfo.color = ''.join(map(lambda x: f'{x:02X}', (mcol['m_r'], mcol['m_g'], mcol['m_b'], mcol['m_a'])))

        if s2rep.features.working_slots:
            if dp_entry['m_workingSetSlotId'] is None:
                # entry without a "working" slot in the lobby might indicate:
                # - game recovered from replay - where particuplar player was either replaced or excluded
                # - game started without lobby (test document mode etc.)
                # - a referee or an observer ??
                # - player that dropped from the game before it has even started ??
                log.warn('"%s" has no working slot assigned' % (pinfo.name))
                pinfo.uid = plist[-2].uid + 1 if len(plist) > 1 else 0
                continue

            for slot_index, sl_slot in enumerate(s2rep.init_data['m_syncLobbyState']['m_lobbyState']['m_slots']):
                if dp_entry['m_workingSetSlotId'] != sl_slot['m_workingSetSlotId']: continue

                pinfo.working_slot = slot_index
                pinfo.uid = sl_slot['m_userId']
                break

            if len(s2rep.init_data['m_syncLobbyState']['m_lobbyState']['m_slots']) == 0:
                pinfo.working_slot = key
                pinfo.uid = plist[-2].uid +1 if len(plist) > 1 else 0
                continue
        else:
            next_slot = plist[-2].working_slot + 1 if len(plist) > 1 else 0
            sl_slot = s2rep.init_data['m_syncLobbyState']['m_lobbyState']['m_slots'][next_slot]
            pinfo.working_slot = next_slot
            pinfo.uid = sl_slot['m_userId']

        if dp_entry['m_observe'] == EObserve.NONE or not s2rep.features.working_slots:
            # attempt to determine the player_id
            # in newer protos we'll relay on `SPlayerSetupEvent` event from the tracker that will be fetched later
            log.info('pinfo %s', pinfo.__dict__)
            if not s2rep.features.working_slots:
                # WoL game events carry a 1-based player id, in lobby slot order
                pinfo.pid = pinfo.working_slot + 1

        if control == EPlayerControl.COMPUTER:
            if pinfo.working_slot is None:
                log.warn('setup_players: COMPUTER player has no working_slot, skipping')
                continue

        if control == EPlayerControl.HUMAN:
            if pinfo.uid is None:
                log.warn('setup_players: HUMAN player has no uid, skipping')
                continue

    if s2rep.features.tracker_player_pid:
        trackerevents = s2rep.decode_tracker_events()
        while True:
            ev = trackerevents.peek()
            if ev['_event'] != 'NNet.Replay.Tracker.SPlayerSetupEvent': break
            ev = next(trackerevents)
            if ev['m_slotId'] is None: continue
            p = find_player(plist, s2rep.features, slot_id=ev['m_slotId'])
            if p is None:
                log.warn('Failed to match a slot_id of %d with a pid of %d' % (ev['m_slotId'], ev['m_playerId']))
                continue
            p.pid = ev['m_playerId']

    observers = list(enumerate(filter(lambda x: x['m_observe'] != EObserve.NONE, s2rep.init_data['m_syncLobbyState']['m_lobbyState']['m_slots'])))

    return plist


def setup_banks(s2rep: S2Replay) -> List[GameBankMeta]:
    BANK_EVENTS = (
        'NNet.Game.SBankFileEvent',
        'NNet.Game.SBankSectionEvent',
        'NNet.Game.SBankKeyEvent',
        'NNet.Game.SBankValueEvent',
        'NNet.Game.SBankSignatureEvent',
    )

    banks = {}

    for x in s2rep.participants:
        if s2rep.features.user_id_driven:
            if x.uid is None: continue
            banks[x.uid] = []
        else:
            if x.pid is None: continue
            banks[x.pid] = []

    gameevents = s2rep.decode_game_events()
    for ev in gameevents:
        if ev['_event'] in BANK_EVENTS:
            puid = ev['_userid']['m_userId'] if s2rep.features.user_id_driven else ev['_playerid']['m_playerId']

            if ev['_event'] == 'NNet.Game.SBankFileEvent':
                player = find_player(s2rep.participants, s2rep.features, puid=puid)
                meta = GameBankMeta(name=ev['m_name'].decode('ascii'), uid=player.uid)
                meta.player = player
                banks[puid].append(meta)

            banks[puid][-1].append_event(ev)
        else:
            if ev['_gameloop'] > 0:
                break
            else:
                continue

    tmpl = []
    for x in banks.values():
        for y in x:
            tmpl.append(y)
    return tmpl
