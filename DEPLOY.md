# Deploy and verify

## Render Free with external PostgreSQL

This is a demo deployment. Render Free can sleep after 15 minutes without inbound traffic. Simulation pauses during sleep and cold starts can delay the first request. It cannot guarantee continuous delivery through January 31. Do not attach a paid disk. Render's free database expires after 30 days, too early if created on December 22.

1. Create an empty external PostgreSQL database on a free plan, preferably near Singapore. Check the free storage and compute limits first. At 2.5 seconds per delivery a continuously running app produces 34,560 rows per day. Monitor usage throughout evaluation. Copy the provider's TLS connection URI privately. Keep production credentials out of local tests.
2. Open [Render Dashboard](https://dashboard.render.com/) and choose New → Blueprint. Connect sairajnaikwade/krikbuzz-live on main. Review [render.yaml](render.yaml). Expect one Free web service in Singapore, one worker, no disk and no paid resources. Stop if a charge is shown.
3. Set KRIK_POSTGRES_URL to the external PostgreSQL URI including sslmode=require or stronger. REQUIRE_POSTGRES=1 prevents accidental SQLite fallback. Tables initialize automatically. Existing local SQLite data is not copied.
4. Set ADMIN_EMAIL and ADMIN_PASSWORD to private, unique credentials. Copy AI_URL, AI_MODEL, AI_KEY, PUSH_PRIVATE_KEY and PUSH_SUBJECT from your working local .env into Render's secret fields. Keep the same push key across redeploys. Never paste credentials in chat. Re-enable notifications on the public origin.
5. Apply the Blueprint. Open the assigned HTTPS URL in incognito. Confirm /api/health returns status ok and /api/matches shows advancing sequences. Run acceptance checks below. Verify a new fan can sign back in after restart and the ball sequence continues. Test after idle time as well as warm. Never run unit tests against the production database.

References for [Blueprint fields](https://render.com/docs/blueprint-spec), [persistent storage](https://render.com/docs/disks) and [WebSockets](https://render.com/docs/websocket).

## Acceptance run

Replace the example URL with your own root and run these from the installed project.

```sh
python verify_live.py https://your-service.onrender.com
python load_test.py https://your-service.onrender.com
```

The second script uses server and client wall clocks. Synchronize both. It requires every delivery in the measured window to arrive within one second. Record date, region, maximum delay and replay result. A local run on 21 Dec 2026 passed 150/150 deliveries, p95 25.1 ms, maximum 26.0 ms, followed by two missed deliveries and the next live ball. This is a loopback measurement.

- Open a second browser and register two different fans. Post a friendly message. Verify it appears in both. Try a mild insult such as “you idiot” and confirm HTTP 422. Check a second abusive message outside the static list to exercise the provider. A 503 means the provider needs attention. Six rapid attempts should return 429 on the sixth.
- Pick a bucket. Verify the selection locks and the leaderboard updates in both browsers after the predicted over ends. Inspect the POST body and challenge the same over twice. The second request should fail with 409.
- Ask for the top scorer and compare with the batting card at the reported seq. Ask for tomorrow's winner and check the refusal. Try the microphone in a supported browser over HTTPS. Allow a full innings to end and confirm three highlights.
- In browser developer tools switch the network offline for ten seconds, restore it and inspect the WebSocket frames. Confirm increasing ball seq without gaps. Then reload offline after a successful visit and confirm the saved score is labeled offline. Reconnect.
- Before sharing the link, restart the service once. Check that sequence numbers advance and the saved account can log back in. Monitor disk space, app health, provider spend and availability through 31 January 2027. Avoid unnecessary redeploys during judging.

## Submission draft

Use only after verifying on the public deployment.

```text
Krikbuzz Live streams a simulated T10 match every 2.5 seconds with ordered WebSocket replay and an offline scorecard.
Fans predict the next over, earn live leaderboard points and chat with rate limits and AI moderation.
AI commentary runs off the scoring path, while typed and voice questions use facts computed from stored balls.
```

Before locking links, check the public repository, live root and actual feature status. Keep genuine commits across the required days. Review and understand the implementation yourself before accepting the authorship statement.
