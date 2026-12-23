#!/usr/bin/env bash
# Run only with disposable local CI services.
set -euo pipefail
: "${KRIK_POSTGRES_URL:?missing isolated PostgreSQL URL}"
: "${KRIK_REDIS_URL:?missing isolated Redis URL}"
pids=()
cleanup() {
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait || true
}
trap cleanup EXIT
for app in server:8000 hub:8001; do
  port=${app#*:}
  python -m uvicorn "${app%:*}:app" --host 127.0.0.1 --port "$port" --workers 1 &
  pids+=("$!")
  curl --silent --show-error --fail --retry 15 --retry-connrefused --retry-delay 1 \
    --max-time 3 "http://127.0.0.1:$port/api/health"
done
python - <<'PY'
import os
import redis
import relay

with redis.Redis.from_url(os.environ["KRIK_REDIS_URL"]) as client:
    assert client.pubsub_numsub(relay.CHANNEL)[0][1] >= 1, "secondary is not subscribed"
    with client.pubsub() as stream:
        stream.subscribe(relay.CHANNEL)
        assert stream.get_message(timeout=5)["type"] == "subscribe"
        assert stream.get_message(timeout=10)["type"] == "message"
PY
python verify_hubs.py http://127.0.0.1:8000 http://127.0.0.1:8001
python load_test.py http://127.0.0.1:8000
