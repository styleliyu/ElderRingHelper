"""Read-only static dialogue analysis; never evaluate game bytecode as Python.

Opcode meanings are cross-checked with ESDLang's EzInfixor/Common documentation.
Unknown expressions remain symbolic and cannot become asserted constants.
"""
from __future__ import annotations

import base64
from collections import deque
import struct

OPS = {0x8C: "+", 0x8E: "-", 0x8F: "*", 0x90: "/", 0x91: "<=", 0x92: ">=",
       0x93: "<", 0x94: ">", 0x95: "==", 0x96: "!=", 0x98: "and", 0x99: "or"}


def expression(encoded: str, arguments: tuple = ()):
    raw = base64.b64decode(encoded, validate=True)
    stack, i = [], 0
    try:
        while i < len(raw):
            op = raw[i]
            i += 1
            if op <= 0x7F:
                stack.append(op - 64)
            elif op in (0x80, 0x81, 0x82):
                fmt, size = {0x80: ("<f", 4), 0x81: ("<d", 8), 0x82: ("<i", 4)}[op]
                stack.append(struct.unpack_from(fmt, raw, i)[0])
                i += size
            elif 0x84 <= op <= 0x8A:
                count = op - 0x84
                args = tuple(stack[-count:]) if count else ()
                if count:
                    del stack[-count:]
                stack.append(("call", stack.pop(), args))
            elif op == 0xB8:
                index = stack.pop()
                stack.append(arguments[index] if type(index) is int and 0 <= index < len(arguments) else ("arg", index))
            elif op in OPS:
                right, left = stack.pop(), stack.pop()
                stack.append((OPS[op], left, right))
            elif op in (0x8D, 0x9A):
                stack.append(("neg" if op == 0x8D else "not", stack.pop()))
            elif op in (0xA1, 0xA6, 0xB7):
                pass
            elif op in (0xB9, 0xBA):
                stack.append(("call_result" if op == 0xB9 else "call_ongoing",))
            else:
                return ("unknown", encoded)
    except (IndexError, struct.error, TypeError):
        return ("unknown", encoded)
    return stack[0] if len(stack) == 1 else ("unknown", encoded)


def flatten_conditions(conditions, arguments=()):
    for condition in conditions:
        # Children inherit the parent's predicate. A false parent excludes both
        # its pass commands and all nested transitions.
        if expression(condition["expression"], arguments) == 0:
            continue
        yield condition
        yield from flatten_conditions(condition["children"], arguments)


def static_commands(graph: dict, *, max_contexts: int = 50_000) -> list[dict]:
    """Walk possible states and propagate exact constant subroutine arguments.

    Dynamic conditions are not claimed to hold. Every result means 'present in
    a potentially reachable script path', not 'currently available in a save'.
    """
    groups = {group["id"]: {state["id"]: state for state in group["states"]} for group in graph["groups"]}
    if not groups:
        return []
    # The engine can enter numbered event groups (1, 1000, 1101, 2000, ...)
    # directly. Compiler subroutines use descending IDs near int32.MaxValue.
    roots = [key for key in groups if key < 0x40000000]
    pending = deque((root, min(groups[root]), ()) for root in roots if groups[root])
    visited, output = set(), []
    while pending:
        group_id, state_id, args = pending.popleft()
        key = (group_id, state_id, args)
        if key in visited:
            continue
        if len(visited) >= max_contexts:
            raise ValueError("ESD context limit exceeded; do not publish truncated dialogue")
        visited.add(key)
        state = groups.get(group_id, {}).get(state_id)
        if state is None:
            continue
        conditions = list(flatten_conditions(state["conditions"], args))
        commands = [*state["entry"], *state["tick"], *state["exit"], *(cmd for c in conditions for cmd in c["commands"])]
        for command in commands:
            values = tuple(expression(arg, args) for arg in command["args"])
            if command["bank"] == 6 and command["id"] in groups:
                pending.append((command["id"], min(groups[command["id"]]), values))
            elif command["bank"] in (1, 5):
                # Bank 5 is a conditional form: predicate, then normal arguments.
                if command["bank"] == 5 and (not values or values[0] == 0):
                    continue
                output.append({"group_id": group_id, "state_id": state_id, "command_id": command["id"],
                               "args": values[1:] if command["bank"] == 5 else values})
        for condition in conditions:
            # False literal branches are absent; arbitrary predicates remain possible.
            if condition["target"] is not None and expression(condition["expression"], args) != 0:
                pending.append((group_id, condition["target"], args))
    return output


def talk_message_ids(start: int, talk_rows: dict[int, dict]) -> tuple[int, ...]:
    """TalkToPlayer addresses a contiguous run of TalkParam rows, not text IDs."""
    output = []
    current = start
    while current in talk_rows:
        if len(output) >= 512:
            raise ValueError("unexpectedly long TalkParam run")
        message = int(talk_rows[current]["msgId"])
        if message > 0:
            output.append(message)
        current += 1
    return tuple(output)
