# Practise the 20-minute walkthrough

Close these notes and explain the code in your own words. Then change one thing and predict which tests will fail.

## Minutes 0–4 · Show the match

Open two windows, make a pick, submit chat and show the next live ball. Trace server.py → simulate → tick → cricket.deliver → commit → broadcast → web/app.js receive → score. Explain why a wide increments seq and total but leaves legalBalls unchanged. Example: 32 runs from 4.2 overs means 26 legal balls, so the run rate is 32 × 6 / 26 = 7.38.

## Minutes 4–8 · Disconnect a fan

Explain the missing-ball example in ARCHITECTURE.md. Draw the timeline around the last stored seq, the socket queue registration and the first await. Why would reading history and only then subscribing miss a ball? Why does reconnect use the last ball rather than the latest commentary edit? Show load_test.py and explain the difference between local and public latency.

## Minutes 8–12 · Stop cheating

Show signup ignoring a supplied role, the bearer lookup, and the server check on simulate. Trace next_pick and the unique pick key. If you predict 0-5 and the over scores 6 you get 3 points. If it scores 11 you get 0. Show which SQL transaction both stores the sixth legal ball and settles picks. Explain how an early chase finish affects a future pick.

## Minutes 12–16 · Explain the AI

Open ai.py. Walk from the last stored innings to facts, then answer. Which fields count toward a batter's runs? Why can't a prompt asking for 999 runs directly change an answer? Explain that a wrong intent is still possible. Demonstrate an unsupported question. Show the difference between fallback lines, model-generated templates and commentary updates. Explain why moderation waits for approval but score broadcasts never wait for commentary.

## Minutes 16–20 · Scale and trade-offs

Explain the estimated 50 MB of raw broadcast data per ball at 100,000 fans. Show the bounded queue. Name three changes needed before adding a second server, including single-producer ownership, shared durable state, and cross-instance delivery with gap repair. Discuss how you would monitor lag, missed seq, queue sizes, SQL latency and provider errors.

## Real follow-up work

- Dec 22 · Walk through cricket.py and add your own deterministic test for ten wickets and the next innings.
- Dec 23 · Deploy, run the public replay check and commit a short test report with genuine measurements.
- Dec 24 · Try English and Hinglish moderation and unsupported questions. Add regression tests for failures.
- Dec 25 · Check microphone permission, offline behaviour and keyboard navigation on your own phone and laptop. Commit actual fixes.
- Dec 26 · Rehearse without notes, check uptime and secrets, then complete the submission once verified. Deadline is Dec 27 at 11:59 PM IST.

Only commit work actually done on each day. Do not backdate changes.
