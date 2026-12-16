#!/usr/bin/with-contenv bashio
# Start the Cellar web server. Options come from /data/options.json (read by the app).
bashio::log.info "Starting Villa Fiori Cellar"
cd /srv
exec /opt/venv/bin/python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --proxy-headers --forwarded-allow-ips="*"
