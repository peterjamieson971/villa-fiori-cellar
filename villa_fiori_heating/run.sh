#!/usr/bin/with-contenv bashio
# Start the heating app. Settings and the schedule live in /data/heating.db.
bashio::log.info "Starting Villa Fiori Heating"
cd /srv
exec /opt/venv/bin/python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --proxy-headers --forwarded-allow-ips '*'
