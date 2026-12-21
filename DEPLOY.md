# Deploy and verify

## Render Blueprint

This option uses a paid web service and persistent disk. Review the displayed recurring charges and model pricing before approval. No purchase is needed to run locally.

1. Open [Render Dashboard](https://dashboard.render.com/) and choose New → Blueprint. Connect GitHub and select sairajnaikwade/krikbuzz-live on main. Render reads [render.yaml](render.yaml). Review the Singapore region, single Starter instance, 5 GB disk at /var/data and health path /api/health. Keep one worker.
2. Set ADMIN_EMAIL to a private unused test address and ADMIN_PASSWORD to a unique password of 16–128 characters. Sign in with those only for admin testing. Do not put them in the repo, issue tracker, screenshots or submission.
3. For NVIDIA NIM, set AI_URL to https://integrate.api.nvidia.com/v1/chat/completions and AI_MODEL to nvidia/nemotron-3-nano-30b-a3b if available to your account. Put a working API key in AI_KEY. Alternatively set all three for another compatible chat completions provider that accepts max_tokens and temperature. Check quota and spending controls first. AI_MAX_RPM defaults to 30, with at most half allocated to background tasks. Set it to fit the actual account quota. The coding assistant and app may share provider limits, so avoid simultaneous heavy usage. Local-only mode does not satisfy the AI requirement.
4. Review the full cost and apply only if acceptable. Watch the build and startup logs. Copy the service HTTPS root, not the dashboard URL. Do not use a static host or ephemeral disk. If already using a persistent Linux server, run the README install steps with the same environment variables, a process supervisor and an HTTPS reverse proxy forwarding WebSocket upgrades.
5. Open the root in an incognito window. There must be no hosting login. Validate /api/health and observe increasing sequence numbers on /api/matches. Check the dashboard logs if the service is unhealthy. Verify actual AI commentary with the script below. The AI enabled label alone only confirms variables are set.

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
