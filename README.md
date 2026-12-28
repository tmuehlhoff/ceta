Protocol of the RS485 interface EBV Ceta 104
================

References:
Original page, aimes at the Gamma Variant: -> https://github.com/bogeyman/gamma/wiki
Reference: https://github.com/bogeyman/gallipoli

How to collect logs: https://github.com/bogeyman/gamma/wiki/Mitmachen

Actual Wiki for the Ceta: https://github.com/tmuehlhoff/ceta/wiki/Protocol

Project for Theta Model: https://github.com/phiresky/ebv-theta-to-mqtt


Telegraf, InfluxDB and Grafana
------------------------------

* [docs/Protocol.md](docs/Protocol.md): decoded frame layout
* `telegraf/ceta_telegraf.py`: reader for Telegraf's `inputs.execd`, needs only the Python standard library
* `grafana/ceta.json`: dashboard; replace the data source uid `ee9eigse028lcc` with your own
* `sudo ./install.sh`: installs all of it on the machine with the RS485 adapter and restarts Telegraf

While Telegraf runs, it holds the port exclusively. Run `sudo systemctl stop telegraf` before using `ceta-parser.py`.
