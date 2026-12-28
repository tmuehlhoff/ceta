#!/bin/sh
# Install the Ceta reader, Telegraf input and Grafana dashboard. Run as root on the target.
set -eu
cd "$(dirname "$0")"
install -D -m 644 telegraf/ceta_telegraf.py /usr/local/lib/ceta/ceta_telegraf.py
install -m 644 telegraf/ceta.conf /etc/telegraf/telegraf.d/ceta.conf
install -D -m 644 telegraf/serial.conf /etc/systemd/system/telegraf.service.d/serial.conf
install -m 640 -g grafana grafana/ceta.json /etc/grafana/provisioning/dashboards/json/ceta.json
systemctl daemon-reload
systemctl restart telegraf
systemctl --no-pager --lines=0 status telegraf
