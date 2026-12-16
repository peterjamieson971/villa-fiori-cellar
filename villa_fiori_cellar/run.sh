#!/usr/bin/with-contenv bashio
# Start the Cellar web server. Options come from /data/options.json (read by the app).
bashio::log.info "Starting Villa Fiori Cellar"
cd /srv
# Port 8099: the full app. Port 8766: the guest door for phones (menu and ordering only).
exec /opt/venv/bin/python3 -m app.serve
