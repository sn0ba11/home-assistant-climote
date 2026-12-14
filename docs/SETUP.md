# Climote onboarding and support

## Before you begin

This is a community integration for Climote heating controllers using the
**Climote web portal**, not a local LAN connection. Climote relays requests to
the physical controller over GSM/SMS. Make sure your service is active and
that the portal works before configuring Home Assistant.

You will need your **Climote device ID**, **portal username**, and **portal
password**. Use only the setup form in Home Assistant to supply these values.
Never paste credentials, cookies, account numbers, screenshots showing personal
information, or raw HTTP traces into public GitHub issues.

## Install and connect

1. In Home Assistant 2026.11 or later open **Settings > Marketplace**.
2. Locate **Climote** (or open this repository as a custom repository while
   the catalog listing is pending) and install it. Restart Home Assistant if
   prompted by Marketplace.
3. Go to **Settings > Devices & services > Add integration > Climote**.
4. Read the SMS/cloud disclosure. Tick the acknowledgement to continue.
5. Enter the same device ID, username and password accepted by
   <https://climote.climote.ie/manager/login>. The password field is masked.
6. After a successful sign-in, set up your heating zones on the dashboard.
7. Open the integration's **Configure** screen to set the physical refresh
   interval, in hours. The default is **24 hours** to limit SMS traffic.

## Behaviour and costs

- Cached portal status is checked about every 5 minutes. These cached reads
  are distinct from a new physical update.
- Requests for fresh physical status are scheduled no more frequently than the
  configured interval and may cause the Climote service to send an SMS to the
  controller. The first restart/setup uses only cached data.
- Sending a boost or temperature command can also cause Climote's cloud to
  communicate with the controller. An HTTP success means the portal accepted
  the command, **not** that the controller confirmed it.
- Cloud outages, GSM issues and an empty SMS allowance can delay updates.
- The integration currently exposes a fixed three-zone layout, with heating
  thermostats for zones 1 and 2 and zone 3 labelled Water. The labels
  (Living, Zone 2, Water) are defaults, not names discovered from the portal.
  The cached server response updates zone status, but does not rename entities
  or discover which zones are enabled on a particular hub.

## Moving from the earlier custom integration

The domain stays `climate_climote`, and the entity unique-ID format is
preserved for existing devices. **Back up your Home Assistant configuration**
before updating. Don't delete your existing Climote integration entry;
install the updated code over it and restart Home Assistant. Your saved
credentials and entity history should remain with the existing entry.

This release adds an introduction step for **new setup**; users with an
existing entry do not have to re-enter their credentials. It also repairs
the physical refresh interval so the value chosen in Configure is respected.

## Troubleshooting

- **Invalid authentication:** Test the same credentials in the Climote portal.
  Use Home Assistant's reauthentication UI if they changed.
- **Cannot connect:** Check internet access and Climote portal status.
- **Unavailable or stale readings:** Check GSM reception and wait for the
  configured physical refresh. Cached state is retained during transient
  portal errors; this means displayed state may be stale.
- **No reading:** Climote may return an unknown temperature, for example on
  a hot-water zone. Unknown does not mean zero degrees.
- **Unexpected page response:** The external portal is undocumented and can
  change; report a redacted issue with Home Assistant version, integration
  version and non-sensitive logs.

## Privacy and support

Credentials are stored only in your Home Assistant config entry and sent to
Climote over HTTPS; the maintainer does not receive them. Diagnostics redact
secrets. See [SECURITY.md](../SECURITY.md) for private vulnerability reporting.
