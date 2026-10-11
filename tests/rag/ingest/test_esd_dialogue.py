import base64

from elden_rag.ingest.esd_dialogue import expression, static_commands, talk_message_ids


def encoded(*values):
    return base64.b64encode(bytes(values)).decode()


def state(number, *, entry=(), conditions=()):
    return dict(id=number, entry=list(entry), tick=[], exit=[], conditions=list(conditions))


def command(value):
    return dict(bank=1, id=1, args=[encoded(value + 64, 0xA1)])


def test_false_parent_excludes_child_transitions_and_pass_commands():
    child = dict(expression=encoded(65), target=2, commands=[command(9)], children=[])
    parent = dict(expression=encoded(64), target=None, commands=[command(8)], children=[child])
    graph = {"groups": [{"id": 1, "states": [state(0, conditions=[parent]), state(2, entry=[command(7)])]}]}
    assert static_commands(graph) == []


def test_external_groups_and_helper_arguments_preserve_exact_talk_ids():
    helper = 0x7FFFFFFF
    call = dict(bank=6, id=helper, args=[encoded(106, 0xA1)])
    dialogue = dict(bank=1, id=1, args=[encoded(64, 0xB8, 0xA1)])
    graph = {"groups": [{"id": 1, "states": [state(0)]},
                         {"id": 1000, "states": [state(0, entry=[call])]},
                         {"id": helper, "states": [state(0, entry=[dialogue])]}]}
    assert [row["args"] for row in static_commands(graph)] == [(42,)]
    assert expression(encoded(0xFF))[0] == "unknown"


def test_talk_runs_stop_at_first_gap_and_skip_empty_messages():
    assert talk_message_ids(10, {10: {"msgId": 123}, 11: {"msgId": -1}, 13: {"msgId": 456}}) == (123,)
