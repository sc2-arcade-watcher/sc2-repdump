import dataclasses
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from functools import cached_property
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Optional
from more_itertools import peekable
from s2repdump.utils import enum

if TYPE_CHECKING:  # battlelobby imports this module
    from s2repdump.battlelobby import BattleLobby


@enum
class EPlayerControl:
    OPEN     = 0
    CLOSED   = 1
    HUMAN    = 2
    COMPUTER = 3


@enum
class EObserve:
    NONE      = 0
    SPECTATOR = 1
    REFEREE   = 2


@enum
class EGameSpeed:
    SLOWER = 0
    SLOW   = 1
    NORMAL = 2
    FAST   = 3
    FASTER = 4


@enum
class EMessageRecipient:
    ALL        = 0
    ALLIES     = 1
    INDIVIDUAL = 2
    BATTLENET  = 3
    OBSERVERS  = 4


@enum
class EBankDataKind:
    FIXED     = 0
    FLAG      = 1
    INT       = 2
    STRING    = 3
    UNIT      = 4
    POINT     = 5
    TEXT      = 6
    COMPLEX   = 7


COLOR_CODES = {
    "B4141E": "Red",
    "0042FF": "Blue",
    "1CA7EA": "Teal",
    "EBE129": "Yellow",
    "540081": "Purple",
    "FE8A0E": "Orange",
    "168000": "Green",
    "CCA6FC": "Light Pink",
    "1F01C9": "Violet",
    "525494": "Light Grey",
    "106246": "Dark Green",
    "4E2A04": "Brown",
    "96FF91": "Light Green",
    "232323": "Dark Grey",
    "E55BB0": "Pink",
    "FFFFFF": "White",
    "000000": "Black",
}


@enum
class EGameRegion:
    UNKNOWN       = 0
    US            = 1
    EU            = 2
    KR            = 3
    # RESERVED_4  = 4
    CN            = 5
    SEA           = 6
    PTR           = 98


@enum
class EGameRealm:
    UNKNOWN       = 0

    US_US         = 1
    US_LATAM      = 2

    EU_EAST       = 1
    EU_WEST       = 2 # Russia only?

    KR_KR         = 1
    KR_TW         = 2

    CN_CN         = 1

    SEA_SEA       = 1

    PTR           = 1


@dataclass
class MapInfo:
    cache_handles: Optional[List[str]] = None
    author_handle: Optional[str] = None


@dataclass
class ReplayInfo:
    title: Optional[str] = None
    client_version: Optional[str] = None
    client_flags: Optional[int] = None
    data_build: Optional[int] = None
    base_build: Optional[int] = None
    ngdp_root_key: Optional[str] = None
    replay_hash: Optional[str] = None
    region: Optional[int] = None
    timestamp: Optional[int] = None
    elapsed_game_loops: Optional[int] = None
    game_length: Optional[str] = None
    map_info: Optional[MapInfo] = None


@dataclass
class ReplayBattleHandles:
    s2mh: Optional[List[str]] = None
    s2mv: Optional[List[str]] = None
    s2ml: Optional[List[str]] = None
    s2ma: Optional[List[str]] = None


@dataclass
class ReplayBattlePlayer:
    toon_name: Optional[str] = None
    battle_tag: Optional[str] = None
    player_scope: Optional[int] = None
    client_id: Optional[int] = None
    toon_handle: Optional[str] = None  # 'region-S2-realm-id', as GameParticipant.handle


@dataclass
class ReplayBattleLobby:
    players: Optional[List[ReplayBattlePlayer]] = None
    resource_handles: Optional[ReplayBattleHandles] = None


class EGameResult(IntEnum):
    UNKNOWN = 0
    WIN = 1
    LOSS = 2
    UNDECIDED = 3


@dataclass
class GameParticipant:
    idx: Optional[int] = None
    pid: Optional[int] = None
    uid: Optional[int] = None
    name: Optional[str] = None
    clan: Optional[str] = None
    ctrl: Optional[str] = None
    handle: Optional[str] = None
    working_slot: Optional[int] = None
    color: Optional[str] = None
    battle_tag: Optional[str] = None
    toon_name: Optional[str] = None
    result: Optional[EGameResult] = None
    team_id: Optional[int] = None


@dataclass
class GameBankMeta:
    name: str
    uid: int
    net_size: float = 0
    content_size: int = 0
    sections_count: int = 0
    keys_count: int = 0
    signed: bool = False

    def __post_init__(self):
        self.player = None
        self.events = []

    def append_event(self, ev):
        self.events.append(ev)

        if ev['_event'] == 'NNet.Game.SBankSectionEvent':
            self.sections_count += 1
            self.content_size += len(ev['m_name'])
        elif ev['_event'] == 'NNet.Game.SBankKeyEvent':
            self.keys_count += 1
            self.content_size += len(ev['m_name'])
            self.content_size += len(ev['m_data'])
        elif ev['_event'] == 'NNet.Game.SBankValueEvent':
            self.content_size += len(ev['m_name'])
            self.content_size += len(ev['m_data'])
        elif ev['_event'] == 'NNet.Game.SBankSignatureEvent' and len(ev['m_signature']) > 0:
            self.signed = True

        self.net_size += ev['_bits'] / 8

    def toJSON(self):
        return dataclasses.asdict(self)


@dataclass
class ProtoFeatures:
    user_id_driven: bool = False
    working_slots: bool = False
    tracker_present: bool = False
    tracker_player_pid: bool = False


@dataclass
class ChatMessage:
    gameloop: int
    time: str
    uid: int
    recipient: str
    message: str


@dataclass
class SC2BankResult:
    uid: int
    name: str
    expected_signature: Optional[str]
    computed_signature: str
    filename: str
    content: str


@dataclass
class ReplayFingerprint:
    hash: str
    map_namespace: int
    player_handles: List[str]
    sync_time: int


@dataclass
class ReplayAttributes:
    # expected to be 0 in all known replays
    source: int = 0
    # unique identifier of the published map/mod document on Battle.net;
    # partition-unique (same map from different regions gets different IDs);
    # 999 is reserved for Blizzard's core namespace
    map_namespace: int = 0
    game: Dict[str, str] = field(default_factory=dict)
    players: Dict[int, Dict[str, str]] = field(default_factory=dict)


class ESBTechType(str, Enum):
    UPGRADE = 'Upgrade'
    INSTALL = 'Install'
    OTHER = 'Other'


class ESBKillClass(str, Enum):
    CAPITAL_SHIP = 'CapitalShip'
    OBF = 'OBF'
    SPAWNED_UNIT = 'SpawnedUnit'
    AI_BASE = 'AIBase'
    AI_TOWER = 'AITower'
    AI_FIGHTER = 'AIFighter'


class ESBResultCondition(str, Enum):
    ENEMY_BASE_DESTROYED = 'EnemyBaseDestroyed'
    ALL_ENEMY_PLAYERS_KILLED = 'AllEnemyPlayersKilled'
    ENEMY_TEAM_SURRENDERED = 'EnemyTeamSurrendered'
    UNKNOWN = 'Unknown'


@dataclass
class SBGamePlayerTechEvent:
    tech_name: str
    tech_type: str
    gameloop: int


@dataclass
class SBGamePlayer:
    unit_type: Optional[str] = None
    ship_type: Optional[str] = None
    ship_kill_count: int = 0
    farm_kill_count: int = 0
    tech_tree: List['SBGamePlayerTechEvent'] = field(default_factory=list)
    died_at: Optional[int] = None
    killed_by: Optional[int] = None
    minerals_count: int = 0
    minerals_current: int = 0
    player_id: Optional[int] = None


@dataclass
class SBGameKillEvent:
    killer_unit_type: str
    killer_player_id: int
    killing_unit_type: Optional[str]
    killing_player_id: Optional[int]
    kill_class: Optional[str]
    minerals_bounty: int
    gameloop: int


@dataclass
class SBGameTeam:
    ai_player: SBGamePlayer
    players: List[SBGamePlayer] = field(default_factory=list)
    has_won: bool = False


@dataclass
class SBGameMatchData:
    teams: List[SBGameTeam] = field(default_factory=list)
    kill_events: List[SBGameKillEvent] = field(default_factory=list)
    winner_team: Optional[int] = None
    result_condition: str = ESBResultCondition.UNKNOWN.value


class ReplayDump:
    """Lazy-loading replay dump. Fields are resolved on first access and cached."""

    def __init__(self, s2rep: 'S2Replay', extract_chat, rebuild_sc2banks, extract_attributes, extract_match_data, extract_fingerprint):
        self._s2rep = s2rep
        self._extract_chat = extract_chat
        self._rebuild_sc2banks = rebuild_sc2banks
        self._extract_attributes = extract_attributes
        self._extract_match_data = extract_match_data
        self._extract_fingerprint = extract_fingerprint

    @property
    def info(self) -> ReplayInfo:
        return self._s2rep.info

    @property
    def lobby(self) -> ReplayBattleLobby:
        return self._s2rep.lobby

    @property
    def battle_lobby(self) -> Optional['BattleLobby']:
        return self._s2rep.battle_lobby

    @cached_property
    def players(self) -> List[GameParticipant]:
        return list(self._s2rep.participants) if self._s2rep.participants else []

    @cached_property
    def chat(self) -> List[ChatMessage]:
        return self._extract_chat(self._s2rep)

    @cached_property
    def banks(self) -> List[GameBankMeta]:
        return self._s2rep.banks if self._s2rep.banks else []

    @cached_property
    def sc2banks(self) -> List[SC2BankResult]:
        if not self._s2rep.banks:
            return []
        return self._rebuild_sc2banks(self._s2rep, False)

    @cached_property
    def attributes(self) -> 'ReplayAttributes':
        return self._extract_attributes(self._s2rep)

    @cached_property
    def match_data(self) -> Optional['SBGameMatchData']:
        return self._extract_match_data(self)

    @cached_property
    def fingerprint(self) -> Optional['ReplayFingerprint']:
        return self._extract_fingerprint(self)


@dataclass
class S2Replay:
    proto_build: Optional[int] = None
    protocol: Any = None
    features: ProtoFeatures = field(default_factory=ProtoFeatures)

    header: Optional[dict] = None
    details: Optional[dict] = None
    init_data: Optional[dict] = None

    info: ReplayInfo = field(default_factory=ReplayInfo)
    lobby: ReplayBattleLobby = field(default_factory=ReplayBattleLobby)
    battle_lobby: Optional['BattleLobby'] = None  # None when absent (WoL) or undecodable
    battle_players: Optional[List[ReplayBattlePlayer]] = None
    participants: Optional[List[GameParticipant]] = None
    banks: Optional[List[GameBankMeta]] = None

    decode_game_attributes: Optional[Callable] = None
    decode_game_events: Optional[Callable] = None
    decode_message_events: Optional[Callable] = None
    decode_tracker_events: Optional[Callable] = None
