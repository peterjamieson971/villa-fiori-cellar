#!/usr/bin/with-contenv bashio
# Start House Tools. No port is published: only Home Assistant's own add-on network can reach it.
bashio::log.info "Starting Villa Fiori House Tools"
cd /srv
exec /opt/venv/bin/python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --no-access-log
