"""Случайная жеребьёвка с запретом отдельных пар."""

import random


def make_assignments(user_ids, excluded_pairs, rng=None):
    """Return giver -> recipient, or None when no valid complete draw exists."""
    users = list(dict.fromkeys(user_ids))
    if len(users) < 2:
        return None
    rng = rng or random
    forbidden = {tuple(sorted(pair)) for pair in excluded_pairs}
    givers = users.copy()
    recipients = users.copy()
    rng.shuffle(givers)
    rng.shuffle(recipients)
    options = {}
    for giver in givers:
        choices = [recipient for recipient in recipients
                   if recipient != giver and tuple(sorted((giver, recipient))) not in forbidden]
        rng.shuffle(choices)
        options[giver] = choices

    recipient_to_giver = {}

    def try_match(giver, seen):
        for recipient in options[giver]:
            if recipient in seen:
                continue
            seen.add(recipient)
            previous = recipient_to_giver.get(recipient)
            if previous is None or try_match(previous, seen):
                recipient_to_giver[recipient] = giver
                return True
        return False

    for giver in givers:
        if not try_match(giver, set()):
            return None
    return {giver: recipient for recipient, giver in recipient_to_giver.items()}
