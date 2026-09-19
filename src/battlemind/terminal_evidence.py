"""Opt-in, post-battle terminal validation. Never a policy/feature input.

Local recorder trust model, not authentication against a malicious writer.
Callers must verify the end-record hash and request/commitment chain separately.
"""
from dataclasses import dataclass

from .acceptance import strict_json
from .reporting import known_gen1_warning

LEGACY = 'legacy-terminal-v1'
PUBLIC_V2 = 'public-terminal-v2'
CLAUSE = '|-message|This battle cannot progress. Endless Battle Clause activated!'
UPSTREAM = '2f5b273925862ac242b419086c1e7a8868b51da1'
BATTLE_SOURCE_SHA256 = '1d413692d0ed518e992593c0644a5456ab5497cbf3baf2542e65d9fba8d054b1'


@dataclass(frozen=True)
class TerminalEvidence:
    contract: str
    battle_id: str
    match: int
    public_turn: int
    internal_turn: int
    outcome: str
    termination_reason: str
    reward: float
    terminal_log_index: int | None
    clause_log_index: int | None
    engine_build: str | None


def check_contract(contract: str) -> None:
    if contract not in (LEGACY, PUBLIC_V2):
        raise ValueError('Unsupported terminal contract')


def validate_terminal(battle: dict, end: dict, events: list[dict], *,
                      contract: str = LEGACY, engine_build: str | None = None) -> TerminalEvidence:
    """Keep the historical check exact; v2 requires explicit pinned-build evidence.

    An ordinary result's cause is unspecified. Only the exact Gen 1 no-progress
    message identifies a supported clause reason; status/frozen Pokemon do not.
    """
    from .trajectory_eligibility import BUILD, natural_reward
    check_contract(contract)
    if contract == LEGACY:
        reward = natural_reward(battle, end, events)
        return TerminalEvidence(contract, end['roomid'], battle['match'], battle['turns'],
            end['turns'], battle['winner'], 'legacy_normal_result', reward, None, None, engine_build)
    if engine_build != BUILD:
        raise ValueError('Unsupported terminal engine build')
    if battle['status'] != 'completed':
        raise ValueError('nonterminal_' + battle['status'])
    if (battle.get('detail') or type(battle['invalid_actions']) is not int
            or battle['invalid_actions'] != 0 or end.get('endType') != 'normal'):
        raise ValueError('abnormal_or_cleanup_outcome')
    if (not isinstance(end['roomid'], str) or not end['roomid'].startswith('battle-gen1ou-')
            or battle['battle_tags'] != [end['roomid']]):
        raise ValueError('terminal_identity_mismatch')
    roles = battle['player_roles']
    if set(roles) != {'a', 'b'} or set(roles.values()) != {'p1', 'p2'}:
        raise ValueError('terminal_player_identity_mismatch')
    public_turn, internal_turn, match = battle['turns'], end['turns'], battle['match']
    if any(type(n) is not int or n < 0 for n in (public_turn, internal_turn, match)):
        raise ValueError('invalid_terminal_turn_or_match')
    if end.get('format') != 'gen1ou':
        raise ValueError('unsupported_terminal_format')
    winner = battle['winner']
    if winner not in ('a', 'b', 'draw'):
        raise ValueError('unknown_terminal_outcome')
    expected = {'a': {'a':'win','b':'loss'}, 'b': {'a':'loss','b':'win'},
                'draw': {'a':'draw','b':'draw'}}[winner]
    if battle['terminal_results'] != expected:
        raise ValueError('conflicting_terminal_results')
    terminal = [e for e in events if e['kind'] == 'terminal']
    if len(terminal) != 2 or {e['player']: e['result'] for e in terminal} != expected:
        raise ValueError('missing_or_conflicting_terminal_events')
    if any(type(e['turn']) is not int or e['turn'] != public_turn for e in terminal):
        raise ValueError('terminal_public_turn_mismatch')
    if any(type(e.get('match')) is not int or e['match'] != match for e in events):
        raise ValueError('terminal_event_identity_or_unscoped_failure')
    if any(e['kind'] not in ('terminal', 'submitted', 'client_log') or
           (e['kind'] == 'client_log' and not known_gen1_warning(e)) for e in events):
        raise ValueError('failure_disconnect_or_unexpected_event')

    inputs = end['inputLog']
    if (len(inputs) < 3 or not inputs[0].startswith('>start ')
            or not inputs[1].startswith('>player p1 ') or not inputs[2].startswith('>player p2 ')):
        raise ValueError('unsupported_engine_initialization')
    if strict_json(inputs[0][7:]).get('formatid') != 'gen1ou':
        raise ValueError('unsupported_engine_initialization_format')
    for i, side in enumerate(('p1', 'p2'), 1):
        if not end[side] or strict_json(inputs[i][11:]).get('name') != end[side]:
            raise ValueError('terminal_player_identity_mismatch')
    if end['p1'] == end['p2']:
        raise ValueError('ambiguous_terminal_player_identity')
    if any(not line.startswith(('>p1 move ', '>p2 move ', '>p1 switch ', '>p2 switch ')) for line in inputs[3:]):
        raise ValueError('admin_or_unsupported_engine_input')

    log = end['log']
    if (not isinstance(log, list) or any(not isinstance(l, str) for l in log)
            or [l for l in log if l.startswith('|gen|')] != ['|gen|1']
            or [l for l in log if l.startswith('|gametype|')] != ['|gametype|singles']):
        raise ValueError('missing_or_unsupported_public_log')
    turns = [(i, l) for i, l in enumerate(log) if l.startswith('|turn|')]
    # The full standard Gen 1 log, not a selected suffix. Turn zero endings are
    # deliberately unsupported until their separate starting protocol is reviewed.
    if not turns or [l for _, l in turns] != [f'|turn|{t}' for t in range(1, len(turns)+1)] or len(turns) != public_turn:
        raise ValueError('missing_or_conflicting_public_turns')
    terminal_lines = [(i, l) for i, l in enumerate(log) if l.startswith('|win|') or l == '|tie']
    expected_line = '|tie' if winner == 'draw' else '|win|' + end[roles[winner]]
    if len(terminal_lines) != 1 or terminal_lines[0][1] != expected_line:
        raise ValueError('missing_or_conflicting_engine_terminal')
    ti = terminal_lines[0][0]
    if turns[-1][0] >= ti or any(l not in ('', '|') for l in log[ti+1:]):
        raise ValueError('ambiguous_terminal_order')
    if end.get('winner') != ('' if winner == 'draw' else end[roles[winner]]):
        raise ValueError('engine_winner_mismatch')
    notices = [(i, l) for i, l in enumerate(log) if l.startswith(('|message|', '|-message|'))]
    if any('turn limit' in l.lower() for _, l in notices):
        raise ValueError('engine_turn_limit_not_rewarded')
    clauses = [(i, l) for i, l in notices if 'Endless Battle Clause' in l]
    ci = None
    reason = 'normal_engine_result_cause_unspecified'
    if clauses:
        if len(clauses) != 1 or clauses[0][1] != CLAUSE:
            raise ValueError('unsupported_or_ambiguous_clause')
        ci = clauses[0][0]
        if (winner != 'draw' or internal_turn != public_turn + 1 or not turns[-1][0] < ci < ti
                or log[ci+1:ti] != ['|']):
            raise ValueError('unsupported_clause_order_or_turns')
        reason = 'gen1_no_progress_endless_battle_clause'
    elif internal_turn != public_turn:
        raise ValueError('unexplained_internal_public_turn_difference')
    return TerminalEvidence(contract, end['roomid'], match, public_turn, internal_turn,
        winner, reason, {'a':1., 'b':-1., 'draw':0.}[winner], ti, ci, engine_build)
