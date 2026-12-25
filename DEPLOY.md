# Deploy and verify

## Render Free with external PostgreSQL

This is a demo deployment. Render Free can sleep after 15 minutes without inbound traffic. Simulation pauses during sleep and cold starts can delay the first request. The simulator resumes from the last stored delivery on startup. Keep the database on persistent storage outside the web service.

1. Create an empty external PostgreSQL database on a free plan, preferably near Singapore. Check the free storage and compute limits first. At 2.5 seconds per delivery a continuously running app produces 34,560 rows per day. Monitor storage growth and connection usage. Copy the provider's TLS connection URI privately. Keep production credentials out of local tests.
2. Open [Render Dashboard](https://dashboard.render.com/) and choose New → Blueprint. Connect sairajnaikwade/krikbuzz-live on main. Review [render.yaml](render.yaml). Expect one Free web service in Singapore, one worker, no disk and no paid resources. Stop if a charge is shown.
3. Set KRIK_POSTGRES_URL to the external PostgreSQL URI including sslmode=require or stronger. REQUIRE_POSTGRES=1 prevents accidental SQLite fallback. Tables initialize automatically. Existing local SQLite data is not copied.
4. Set ADMIN_EMAIL and ADMIN_PASSWORD to private, unique credentials. Copy AI_URL, AI_MODEL, AI_KEY, PUSH_PRIVATE_KEY and PUSH_SUBJECT from your working local .env into Render's secret fields. Keep the same push key across redeploys. Never paste credentials in chat. Re-enable notifications on the public origin.
5. Apply the Blueprint. Open the assigned HTTPS URL in incognito. Confirm /api/health returns status ok and /api/matches shows advancing sequences. Run acceptance checks below. Verify a new fan can sign back in after restart and the ball sequence continues. Test after idle time as well as warm. Never run unit tests against the production database.

References for [Blueprint fields](https://render.com/docs/blueprint-spec), [persistent storage](https://render.com/docs/disks) and [WebSockets](https://render.com/docs/websocket).

## Verify a deployment

Run these checks from the repository root with the project environment active. Use a deployment you control. Replace the URL with your service origin.

**PowerShell**

```powershell
$site = "https://your-service.onrender.com"
Invoke-RestMethod "$site/api/health"
python verify_live.py $site
python verify_grounding.py $site
python verify_extended.py $site
```

**macOS or Linux**

```sh
site=https://your-service.onrender.com
curl -fsS "$site/api/health"
python verify_live.py "$site"
python verify_grounding.py "$site"
python verify_extended.py "$site"
```

| Check | What to look for |
| --- | --- |
| Health | The response is `{"status":"ok"}`. This checks simulator freshness. Verify the actual delivery interval separately. |
| Live AI | A new delivery has model commentary and the top-scorer reply reports `source=model`. |
| Grounding | Four statistics match the stored innings at the returned sequence. Four unsupported questions receive refusals. Inspect the printed source to distinguish model classification from a local fallback. |
| Extended WebSocket test | Each of 50 sockets receives the same 30 consecutive live balls. Check the maximum latency, clock bounds, delivery interval and ordered replay after disconnect. |

Synchronize the test machine's clock before measuring latency. Record initial page load separately because the extended test measures the stream after all sockets connect. The two AI scripts together send nine Ask requests when they complete. The WebSocket test creates no accounts or chat messages.

### Browser and write checks

- Open a clean browser session. Confirm the score advances, then go offline for ten seconds. Reconnect and check that the feed fills in missing deliveries in order.
- After an online visit, reload offline and open the saved scorecard. Restore connectivity before testing voice input or enabling wicket alerts.
- Use a disposable environment for `verify_moderation.py` and `verify_predictions.py`. Pass the service origin as the first argument. These scripts leave test accounts, a chat message or prediction history behind.
- To verify persistence in staging, record the latest sequence, restart the worker, then confirm the same fan can sign in and the sequence advances from its previous value.

## Troubleshooting

| Symptom | First checks |
| --- | --- |
| Render returns 502 | Compare the failure time with service events and startup logs. Check the port binding and database connectivity. Retry the root and health endpoint once startup completes. |
| Health returns 503 | Check whether the simulator has committed a ball in the last 12 seconds. Inspect database latency, free space and worker logs. |
| Chat returns 503 | Check the moderation provider and request budget. The server withholds unapproved messages during an outage. |
| Commentary appears late | Check whether a later commentary event updates the same sequence. The simulator continues while model requests run in the background. |
| Replay fails | Check the last processed ball sequence and the configured database. A client requesting a future sequence needs a fresh snapshot. |

For documentation-only commits, include `[skip render]` in the commit message to avoid an unnecessary automatic deployment. Keep deployments enabled for application changes.
