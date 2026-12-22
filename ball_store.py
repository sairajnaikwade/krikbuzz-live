"""Versioned database encoding only. Public API and Redis always use objects."""
import json
import os

# Never reorder these fields. New shapes fall back to ordinary JSON objects.
EVENT_V1 = (
    "type matchId seq innings team batter bowler over ball code runs legal bat "
    "wicket total wickets legalBalls overs target runRate overRuns extras ended "
    "overEnded ts commentary ai"
).split()
STATE_V1 = "innings runs wickets legal overRuns pair target ended totalExtras".split()


def encode(record, fields):
    if os.getenv("KRIK_COMPACT") == "1" and record.keys() == set(fields):
        return json.dumps([1, *(record[k] for k in fields)], separators=(",", ":"))
    return json.dumps(record)


def decode(raw, fields):
    values = json.loads(raw)
    if isinstance(values, dict):
        return values
    if not isinstance(values, list) or not values or values[0] != 1:
        raise ValueError("Unknown stored delivery format")
    return dict(zip(fields, values[1:], strict=True))


def event(raw):
    return decode(raw, EVENT_V1)


def state(raw):
    return decode(raw, STATE_V1)


def save_event(record):
    return encode(record, EVENT_V1)


def save_state(record):
    return encode(record, STATE_V1)
