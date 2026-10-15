import hashlib
from typing import Dict, List, Optional
from s2repdump.proc import log
from s2repdump.reader import load_replay, find_player_by_pid
from s2repdump.types import S2Replay, ChatMessage, SC2BankResult, ReplayAttributes, ReplayFingerprint, EMessageRecipient, ReplayDump
from s2repdump.bank import GameBankStorage
from s2repdump.sbr import extract_match_data

GAME_SCOPE = 16


def extract_chat(s2rep: S2Replay) -> List[ChatMessage]:
    results = []
    for ev in s2rep.decode_message_events():
        if ev['_event'] != 'NNet.Game.SChatMessage':
            continue

        if '_userid' in ev:
            # Observers have user IDs and chat events, but are absent from
            # replay.details and therefore from s2rep.participants. Keep the
            # ID supplied by the event; ChatMessage does not need an author object.
            uid = ev['_userid']['m_userId']
        elif '_playerid' in ev:
            # Older protocols identify the author by player ID instead.
            uid = find_player_by_pid(s2rep.participants, ev['_playerid']['m_playerId']).uid
        else:
            raise Exception('couldn\'t determine user')

        secs = ev['_gameloop'] / 16
        msg = ev['m_string'].decode('utf8', 'replace')

        results.append(ChatMessage(
            gameloop=ev['_gameloop'],
            time='%d:%02d:%02d' % (secs / 3600, secs % 3600 / 60, secs % 60),
            uid=uid,
            recipient=EMessageRecipient[ev['m_recipient']].lower(),
            message=msg,
        ))
    return results


def rebuild_sc2banks(s2rep: S2Replay, compact: bool) -> List[SC2BankResult]:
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

        results.append(SC2BankResult(
            uid=gbmeta.player.uid,
            name=bank_store.name,
            expected_signature=expected_signature,
            computed_signature=computed_signature,
            filename=bank_store.filename(s2rep.info.map_info.author_handle, gbmeta.player.handle),
            content=bank_store.tostring(not compact),
        ))
    return results


def extract_attributes(s2rep: S2Replay) -> ReplayAttributes:
    raw = s2rep.decode_game_attributes()
    game: Dict[str, str] = {}
    players: Dict[int, Dict[str, str]] = {}

    for scope_id, scope in raw['scopes'].items():
        flat: Dict[str, str] = {}
        for attrid, entries in scope.items():
            entry = entries[0]
            ns = entry['namespace']
            val = entry['value']
            if isinstance(val, bytes):
                val = val.decode('utf-8', 'replace')
            flat[f'{ns}/{attrid}'] = val.strip()

        if scope_id == GAME_SCOPE:
            game = flat
        else:
            players[scope_id] = flat

    return ReplayAttributes(
        source=raw['source'],
        map_namespace=raw['mapNamespace'],
        game=game,
        players=players,
    )


def extract_fingerprint(dump: 'ReplayDump') -> Optional[ReplayFingerprint]:
    # NOTE: resumed replays (takeover feature) may produce a different fingerprint
    # if the player list changes between the original and resumed game
    s2rep = dump._s2rep

    map_namespace = dump.attributes.map_namespace
    if not map_namespace:
        return None

    handles = sorted(p.handle for p in dump.players if p.handle is not None)
    if not handles:
        return None

    sync_time = None
    for ev in s2rep.decode_game_events():
        if ev['_event'] == 'NNet.Game.SSetSyncPlayingTimeEvent':
            sync_time = ev['m_syncTime']
            break
        if ev['_gameloop'] > 0:
            break

    if sync_time is None:
        return None

    payload = f"map_namespace={map_namespace}\nhandles={','.join(handles)}\nsync_time={sync_time}\n"
    digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()

    return ReplayFingerprint(
        hash=digest,
        map_namespace=map_namespace,
        player_handles=handles,
        sync_time=sync_time,
    )


def parse_replay(filename: str, strict: bool = False) -> ReplayDump:
    """Parse a replay file. Fields are lazy-loaded on first access."""
    s2rep = load_replay(filename, strict=strict)
    return ReplayDump(s2rep, extract_chat, rebuild_sc2banks, extract_attributes, extract_match_data, extract_fingerprint)
