"""Ten-over exhibition, one-based innings and over numbers."""

from random import choices

TEAMS = ["Mumbai", "Chennai"]
PLAYERS = [
    "A.Joshi V.Shah S.Rao I.Naik M.Das K.Roy H.Singh T.Jain P.Bose R.Dev N.Soni".split(),
    "V.Raman D.Kumar B.Iyer G.Patel Y.Khan S.Menon A.Kulkarni N.Reddy P.Gupta A.Sen R.Pillai".split(),
]
OVERS = 10
BUCKETS = ["0-5", "6-10", "11+"]


def bucket(runs):
    return BUCKETS[int(runs > 5) + int(runs > 10)]


def points(pick, runs):
    distance = abs(BUCKETS.index(pick) - BUCKETS.index(bucket(runs)))
    return [10, 3, 0][distance]


def start(innings=1, target=None):
    return dict(
        innings=innings,
        runs=0,
        wickets=0,
        legal=0,
        overRuns=0,
        pair=[0, 1],
        target=target,
        ended=False,
        totalExtras=0,
    )


def deliver(previous, seq, outcome=None):
    s = previous.copy()
    if previous["ended"]:
        target = previous["runs"] + 1 if previous["innings"] % 2 else None
        s = start(previous["innings"] + 1, target)
    team = (s["innings"] - 1) % 2
    over = 1 + s["legal"] // 6
    a, b = s["pair"]
    code = (
        outcome
        or choices(
            ["0", "1", "2", "3", "4", "6", "W", "Wd", "Nb"],
            [28, 32, 12, 1, 13, 6, 5, 2, 1],
        )[0]
    )
    legal = code not in ("Wd", "Nb")
    bat = int(code) if code.isdigit() else 0
    runs = bat + int(not legal)
    s["totalExtras"] += runs - bat
    s["runs"] += runs
    s["overRuns"] += runs
    s["legal"] += int(legal)
    s["wickets"] += int(code == "W")
    s["ended"] = bool(
        s["legal"] == OVERS * 6
        or s["wickets"] == 10
        or (s["target"] and s["runs"] >= s["target"])
    )
    complete = legal and s["legal"] % 6 == 0
    ball = dict(
        type="ball",
        matchId="demo",
        seq=seq,
        innings=s["innings"],
        team=TEAMS[team],
        batter=PLAYERS[team][a],
        bowler=PLAYERS[1 - team][10 - (over - 1) % 5],
        over=over,
        ball=(previous["legal"] % 6 if not previous["ended"] else 0) + 1,
        code=code,
        runs=runs,
        legal=legal,
        bat=bat,
        wicket=code == "W",
        total=s["runs"],
        wickets=s["wickets"],
        legalBalls=s["legal"],
        overs=f'{s["legal"]//6}.{s["legal"]%6}',
        target=s["target"],
        runRate=round(s["runs"] * 6 / s["legal"], 2) if s["legal"] else 0,
        overRuns=s["overRuns"],
        extras=s["totalExtras"],
        ended=s["ended"],
        overEnded=complete or s["ended"],
    )
    if code == "W":
        a = s["wickets"] + 1
    if bat % 2:
        a, b = b, a
    if complete:
        a, b = b, a
        s["overRuns"] = 0
    s["pair"] = [a, b]
    return s, ball
