# Home automation configuration

Configuration snapshot for native Home Assistant, Node-RED, Zigbee2MQTT and Grott.
Replace placeholders locally and keep live credentials outside this repository.

- Home Assistant 2026.12.0 uses the YAML files in `home-assistant/`. Dashboard exports are in `home-assistant/ui/`.
- Node-RED 5.0.10 uses the included flow export and package manifests. Configure editor login separately.
- Grott 2.8.3 (upstream commit `fb52e2d`) uses SPF decoding. Set the router's per-device DNS option for the CubeWiFi to point to the dedicated DNS listener.
- Zigbee2MQTT upstream commit `11eb3b1` uses the Sonoff ZBDongle-P coordinator. The firmware filename is `CC1352P2_CC2652P_launchpad_coordinator_20250321.hex`.
- Systemd service files are grouped under `systemd/`. Adjust paths and addresses for the destination host.
