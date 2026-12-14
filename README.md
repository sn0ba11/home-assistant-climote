# Climote for Home Assistant

![Climote community integration icon](custom_components/climate_climote/brand/icon.png)

[![Open your Home Assistant instance and start setting up Climote](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=climate_climote)

**Community-maintained integration; not affiliated with or supported by Climote or Home Assistant.**

A Home Assistant custom integration for the [Climote](https://climote.ie/)
remote heating controller. It polls the Climote web portal
(`climote.climote.ie`) and exposes fixed heating-zone climate entities
(zones 1 and 2), with timed boost controls for three zone IDs.

This is a modernised, security-hardened fork of the original
[`home-assistant-climote`](https://github.com/encryptix/home-assistant-climote)
integration, originally maintained by `encryptix` and other contributors:
fully async, config-flow based, with a
data update coordinator, diagnostics, tests, and no credential logging.

## Supported hardware / account assumptions

- A Climote hub registered on the Climote web portal
  (<https://climote.climote.ie/manager/login>), with working portal
  credentials: your **Climote device ID** (the number on your unit/account),
  **username** and **password**.
- A typical three-zone Climote hub (usually two heating zones and one hot-water
  zone). The integration does not currently discover which zones are enabled.
- **Cloud dependency:** everything goes through Climote's cloud service,
  which relays commands to the hub **over SMS**. There is no local API. If
  the portal is down, or the hub has no GSM signal or SMS credit, the
  integration cannot reach your heating.

## Install from Home Assistant Marketplace

For **Home Assistant 2026.11.0 or newer**, open **Settings → Marketplace** and
search for **Climote**. The integration was accepted into the community
catalog on 14 December 2026; new entries may take several hours to propagate.
If it is not visible yet, use [the repository link in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?repository=sn0ba11/home-assistant-climote)
or add `https://github.com/sn0ba11/home-assistant-climote` as a custom
integration repository.

### First-time onboarding

1. Make sure your Climote heating controller is registered and can be accessed
   through the [Climote web portal](https://climote.climote.ie/manager/login).
2. Locate the **Climote device ID** shown in the portal, plus your portal
   username and password. **Do not post these details in a GitHub issue.**
3. In Home Assistant, go to **Settings → Devices & services → Add integration**
   and search for **Climote**.
4. Read the cloud/SMS disclosure and acknowledge it. The integration uses
   Climote's cloud portal, which relays physical updates using GSM/SMS. It is
   not a local integration. Physical polls may use your SMS allowance or cost
   money, depending on your service.
5. Enter the three credentials in the password-protected setup form. Home
   Assistant validates them with Climote; the maintainer never receives them.
6. After connecting, open the integration's **Configure** screen to set the
   physical refresh interval (default **24 hours**) and boost duration.

The portal's *cached status* is read every five minutes without requesting
another physical SMS update; actual device refreshes follow the configured
interval. Setup does not force an immediate physical refresh.

For troubleshooting and upgrade considerations, see [SETUP.md](docs/SETUP.md).

### Legacy HACS installation

1. On Home Assistant versions with HACS instead of Marketplace, open **HACS**.
2. Menu (⋮) → **Custom repositories**.
3. Add `https://github.com/sn0ba11/home-assistant-climote` with type **Integration**.
4. Search for **Climote** in HACS, download it, and restart Home Assistant.
5. Go to **Settings → Devices & services → Add integration → Climote** and
   enter your Climote device ID, username and password. Credentials are
   validated against the portal during setup.

Manual installation: copy `custom_components/climate_climote` into your
Home Assistant `custom_components` directory and restart.

## Entities created

The current integration creates zone controls for a fixed three-zone Climote
layout: **Living** (zone 1), **Zone 2** (zone 2), and **Water** (zone 3).
These are default labels, **not names discovered from your heating schedule**.
It does not currently discover which zones are enabled on your particular hub.
Zones without data may therefore have controls that do not reflect a usable
zone. Check your Climote portal before using any boost or temperature control.

| Entity | Description |
| --- | --- |
| `climate.<zone>` | Created for **zones 1 and 2**, even if the portal has not supplied temperature readings. There is no climate entity for zone 3 (Water). Current/target temperature may be unknown until reported; their absence does not suppress entity creation. `HVACMode.HEAT` reflects an active timed boost. |
| `button.<zone>_boost` | Start a timed boost using the zone's configured duration. |
| `button.<zone>_stop_boost` | Stop an active boost. |
| `select.<zone>_boost_duration` | Boost duration (0.5–9 hours) used by the boost button and by setting the climate entity to HEAT. Local setting, restored across restarts. |
| `sensor.<zone>_boost_remaining` | Minutes of boost remaining, corrected for the device/server clock offset (midnight-rollover safe) and counted down between polls. |

The **Heating Running** binary sensor is created only for zone 1. Its state
reflects that zone's reported boost/burner activity; it does not aggregate
all heating zones.

## Options

- **Refresh interval** (hours): how often the device is polled. Each forced
  poll triggers an SMS round-trip to your hub, so keep this high (default 24
  hours). Cached portal status is read every five minutes (no new physical
  SMS request); state is also updated locally after every successful command.
- **Default boost duration**: initial boost duration for zones.

Changing options never touches your stored credentials. If Climote rejects
the credentials, Home Assistant starts a re-authentication flow.

## Credential handling

- Credentials are stored in the Home Assistant config entry (like any other
  integration) and sent only to `https://climote.climote.ie` over TLS with
  certificate validation enabled.
- Credentials, session tokens, cookies and raw Climote responses are never
  logged, at any log level.
- Diagnostics downloads redact the device ID, username and password.
- Note for the curious: the Climote login form's field names do not match
  their contents (the `username` field carries the device ID, `password` the
  username, and `passcode` the password). This is how the live service
  works and is preserved deliberately.

## Troubleshooting

- **Setup fails with "invalid authentication"** – log in at
  <https://climote.climote.ie/manager/login> with the same three values to
  confirm they work.
- **Setup fails with "unexpected response"** – Climote changed their web
  pages, or the portal is showing a maintenance page. Check the portal in a
  browser; if it works there, open an issue.
- **Entities are unavailable** – the last poll failed (portal unreachable or
  the hub did not answer the SMS within ~2 minutes). They recover on the
  next successful poll; check the hub's GSM signal.
- **Temperatures show as unknown** – Climote reported no reading (`--`).
  This is expected for hot water zones and while the hub is offline.
- Enable debug logging with:

  ```yaml
  logger:
    logs:
      custom_components.climate_climote: debug
  ```

  Debug logs are safe to share; they contain no credentials.

## Known limitations

- The Climote web interface is **undocumented**; this integration scrapes
  it. Climote can break it at any time by changing their HTML.
- Commands are considered successful when the portal accepts them (HTTP
  200); the portal gives no reliable confirmation that the SMS reached the
  hub.
- Polling is slow and expensive (SMS), so state between polls is partly
  computed locally (boost countdown, state applied after commands).
- Stopping a boost sends a boost with duration `0`, mirroring the portal's
  behaviour.

## Development

```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python homeassistant pytest-homeassistant-custom-component ruff
.venv/bin/python -m pytest tests
.venv/bin/ruff check custom_components tests
```

Tests use sanitised HTML/JSON fixtures only; no live requests are made.
