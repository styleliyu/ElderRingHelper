"""Independently reviewed seller errors in the original player-v5 snapshot."""

MISPLACED_SHOPS = frozenset({
    *(f"er-ap:7770456:{slot}:er:goods:7001" for slot in (900001, 900011, 900021, 900031)),
    *(f"er-ap:7770458:{slot}:er:goods:7020" for slot in (900003, 900013, 900023, 900033)),
    "er-ap:7770013:101879:er:goods:8500",
})
