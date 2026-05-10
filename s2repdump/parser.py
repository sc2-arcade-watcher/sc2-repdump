from typing import List
from s2repdump.proc import log
from s2repdump.reader import load_replay, find_player_by_uid, find_player_by_pid
from s2repdump.types import S2Replay, ChatMessage, SC2BankResult, EMessageRecipient, ReplayDump
from s2repdump.bank import GameBankStorage


def extract_chat(s2rep: S2Replay) -> List[ChatMessage]:
    results = []
    for ev in s2rep.decode_message_events():
        if ev['_event'] != 'NNet.Game.SChatMessage':
            continue

        if '_userid' in ev:
            participant = find_player_by_uid(s2rep.participants, ev['_userid']['m_userId'])
        elif '_playerid' in ev:
            participant = find_player_by_pid(s2rep.participants, ev['_playerid']['m_playerId'])
        else:
            raise Exception('couldn\'t determine user')

        secs = ev['_gameloop'] / 16
        msg = ev['m_string'].decode('utf8', 'replace')

        results.append(ChatMessage(
            gameloop=ev['_gameloop'],
            time='%d:%02d:%02d' % (secs / 3600, secs % 3600 / 60, secs % 60),
            uid=participant.uid,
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


def parse_replay(filename: str, strict: bool = False) -> ReplayDump:
    """Parse a replay file. Fields are lazy-loaded on first access."""
    s2rep = load_replay(filename, strict=strict)
    return ReplayDump(s2rep, extract_chat, rebuild_sc2banks)
