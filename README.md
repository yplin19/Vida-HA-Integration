# VIDA Gateway — Home Assistant integration

A custom [Home Assistant](https://www.home-assistant.io/) integration that brings
the Z‑Wave devices from a **VIDA by Fermax** smart‑home gateway (OEM **Dusun
DSGW‑090**, firmware "vida") into a **local** Home Assistant instance.

It talks **directly to the gateway's local HTTP + WebSocket API** on your LAN —
**no cloud account and no MQTT broker required.** Devices appear as native HA
entities and update live.

> **Scope.** This project's goal is to integrate the VIDA gateway into a local
> Home Assistant. Exposing those entities onward to **Apple Home / Google /
> Alexa** is then just standard Home Assistant (e.g. the built‑in HomeKit
> Bridge) and is left to you — see [Beyond HA](#beyond-ha-optional).

> **Unofficial — not a VIDA/Fermax product.** This is a community integration,
> **not affiliated with, provided by, or endorsed by** VIDA, Fermax, Dusun or
> Philio. It was built by reverse‑engineering the gateway's own web UI, so a
> firmware update could change or break it. Use at your own risk.

> **Z‑Wave only (for now).** The gateway also has a **Zigbee** radio, but this
> integration currently handles **Z‑Wave devices only**. Zigbee support is **not
> implemented yet** and may be added in the future — the gateway exposes a
> parallel `/ws/zigbee` API for it.

---

## What you get

Paired to the gateway, devices show up in HA as:

| Z‑Wave | HA entity |
|--------|-----------|
| Multilevel/Binary Sensor (motion, temperature, humidity, illuminance, …) | `sensor` / `binary_sensor` |
| Battery | `sensor` (+ low‑battery `binary_sensor`) |
| Configuration parameters | writable `number` (config category) |
| Multilevel Switch (dimmer) | `light` with brightness |
| Binary Switch | `switch` |
| per node | **Re‑interview** `button` |

Plus a **Gateway** hub device with diagnostics (CPU / memory / storage / last
boot / IP / cloud‑connection / **Z‑Wave driver** status) and action buttons: **Restart Z‑Wave driver**,
**Add Z‑Wave device** (inclusion) and **Remove Z‑Wave device** (exclusion).

New nodes are **auto‑included** as you pair them; excluded nodes are
**auto‑removed** from HA.

---

## Requirements

- **Home Assistant 2024.12 or newer** (2026.3+ to show the bundled brand icon).
- Your HA host can **reach the gateway over the LAN** (same subnet / routable).
  If HA runs in a VM, use **bridged** networking so it's a first‑class LAN device.
- The gateway's **web‑UI login** (username + password; default user is `admin`).
- The gateway powered and on the network (PoE or a 5 V/2 A USB‑A supply — its
  USB‑C port is power‑only and a computer's USB‑C port won't drive it).

---

## Installation

### Option A — HACS (recommended)

1. In Home Assistant, open **HACS**.
2. **⋮ → Custom repositories** → add this repository's URL, category
   **Integration** → **Add**.
3. Find **VIDA Gateway** in HACS and **Download** it.
4. **Restart Home Assistant.**

### Option B — Manual

1. Copy the `custom_components/vida/` folder into your HA config directory so it
   ends up at `config/custom_components/vida/`.
2. **Restart Home Assistant.**

### Option C — Home Assistant Container (Docker)

The Docker ("Container") install of HA has no add‑on store, and HACS needs extra
setup there. The simplest route is to keep HA's config folder on the host and copy
the integration into it yourself.

**1. Map the HA config folder to the host.** HA keeps everything under `/config`
inside the container. Bind‑mount a host folder there, e.g. `ha-config/`:

```yaml
# docker-compose.yml
services:
  homeassistant:
    container_name: homeassistant
    image: ghcr.io/home-assistant/home-assistant:stable
    volumes:
      - ./ha-config:/config          # host folder  →  container /config
      - /etc/localtime:/etc/localtime:ro
      - /run/dbus:/run/dbus:ro
    environment:
      - TZ=Etc/UTC                   # set your own time zone
    network_mode: host               # LAN access to the gateway + mDNS for HomeKit
    privileged: true
    restart: unless-stopped
```

Or with plain `docker run`:

```sh
docker run -d --name homeassistant --restart=unless-stopped --privileged \
  --network=host -e TZ=Etc/UTC \
  -v "$PWD/ha-config:/config" \
  -v /etc/localtime:/etc/localtime:ro -v /run/dbus:/run/dbus:ro \
  ghcr.io/home-assistant/home-assistant:stable
```

> Host networking behaves as expected on a **Linux** host. Docker Desktop on
> macOS/Windows runs containers inside its own VM, so mDNS (HomeKit discovery)
> won't reach your LAN from there.

If HA is already running, find where its `/config` lives on the host:

```sh
docker inspect homeassistant \
  --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{println}}{{end}}'
```

**2. Clone this repo and copy the component in** (run on the host, next to
`ha-config/`):

```sh
git clone https://github.com/yplin19/Vida-HA-Integration.git
mkdir -p ha-config/custom_components
cp -R Vida-HA-Integration/custom_components/vida ha-config/custom_components/
```

No git? Download the repo ZIP from GitHub, extract it, and copy its
`custom_components/vida/` folder the same way.

> **Copy, don't symlink.** A symlink from `ha-config/custom_components/vida` to
> a clone *outside* `ha-config/` won't resolve inside the container, because
> the container can only see the mounted folder.

**3. Check the folder structure.** The `vida` folder must sit **directly** under
`custom_components/`, with `manifest.json` at its top level:

```text
ha-config/                        ← mounted as /config in the container
├── configuration.yaml
├── .storage/
└── custom_components/
    └── vida/                     ← the integration (domain "vida")
        ├── __init__.py
        ├── manifest.json
        ├── api.py
        ├── binary_sensor.py
        ├── button.py
        ├── config_flow.py
        ├── const.py
        ├── coordinator.py
        ├── entity.py
        ├── gateway.py
        ├── light.py
        ├── mapper.py
        ├── number.py
        ├── sensor.py
        ├── strings.json
        ├── switch.py
        ├── brand/
        │   ├── icon.png
        │   ├── icon@2x.png
        │   ├── logo.png
        │   └── logo@2x.png
        └── translations/
            └── en.json
```

These are wrong and HA won't load them:

```text
custom_components/vida/vida/manifest.json                          ✗ one level too deep
custom_components/Vida-HA-Integration/custom_components/vida/...   ✗ whole repo copied
```

To confirm the container sees the files:

```sh
docker exec homeassistant ls /config/custom_components/vida
```

**4. Restart the container**, then continue with [Setup](#setup):

```sh
docker restart homeassistant        # or: docker compose restart homeassistant
```

HA will log a warning that `vida` is a custom integration it hasn't tested. That
warning is expected.

**Updating:** pull the repo, copy the folder over again, and restart. Code changes
need a full restart; reloading the integration isn't enough.

```sh
git -C Vida-HA-Integration pull
rsync -a --delete --exclude __pycache__ \
  Vida-HA-Integration/custom_components/vida/ ha-config/custom_components/vida/
docker restart homeassistant
```

---

## Setup

1. **Settings → Devices & Services → Add Integration** → search **“VIDA”**.
2. Enter:
   - **Host** — the gateway's address, e.g. `192.168.1.50` (or `http://192.168.1.50`).
   - **Username / Password** — your gateway web‑UI credentials.
3. Submit. The integration logs in, discovers the paired nodes, and creates a
   **Gateway** device plus a device per node.

If the credentials ever change, HA will prompt you to **re‑authenticate**.

### Options

**Settings → Devices & Services → VIDA → Configure** lets you set the **full
resync interval** (default 300 s). Live changes arrive over the WebSocket; the
resync is a safety net.

---

## Using it

### Add a device (inclusion)
1. Press **Add Z‑Wave device** on the Gateway device in HA.
2. Within the timed window, put the device into inclusion (for VIDA/NEO/Philio
   modules: **triple‑press the Action button within 2 s**).
3. The new node appears automatically.

> **Battery (sleeping) devices** — e.g. a PIR — only finish their Z‑Wave
> *interview* while awake. **Keep the device awake** (press its button
> repeatedly, within ~1 m of the gateway) until it's fully interviewed, or its
> values will stay frozen (no updates). Mains devices interview instantly.

### Remove a device (exclusion)
1. Press **Remove Z‑Wave device**.
2. Triple‑press the device's Action button. The node — and its HA device/entities
   — are removed automatically.

### Other controls
- **Re‑interview** (per node) — re‑reads a node; useful after a settings change
  or an incomplete interview.
- **Restart Z‑Wave driver** — if the gateway's Z‑Wave service wedges. (A brief
  error during restart is normal; it recovers on its own.)

---

## How it works

- **Auth:** `POST /api/login` returns a bearer token; the client re‑logs in on 401.
- **Read:** `GET /api/zwave/nodes/{id}` returns each node's values with
  Home‑Assistant‑ready metadata (device class, unit, state class, writable).
- **Live updates:** a WebSocket (`/ws/zwave`) streams `value_updated` and node
  lifecycle events.
- **Write:** `POST /api/zwave/nodes/{id}/command` with **object** args, e.g.
  dimmer `{"cc":38,"command":"set","args":{"value":50,"duration":0}}`, config
  `{"cc":112,"command":"set","args":{"parameterNumber":15,"value":5}}`.

No data leaves your network.

---

## Beyond HA (optional)

Once your devices are in Home Assistant, exposing them to a voice/home ecosystem
is standard HA and **your choice**:

- **Apple Home:** add the built‑in **HomeKit Bridge** integration and include the
  `vida` entities, then pair it in the iOS Home app (a HomePod/Apple TV acts as
  the hub). HomeKit discovery needs HA reachable via mDNS on the HomePod's LAN —
  another reason to run HA on bridged/real networking rather than NAT.
- **Google / Alexa:** use their respective HA integrations.

This project does not configure any of those for you.

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---------|--------------------|
| A newly paired device doesn't appear | Make sure the Z‑Wave driver is **running**; battery devices must be kept **awake** until interviewed. |
| Sensor values never change | Interview didn't complete (no Lifeline association). Re‑pair and keep the device awake, or use **Re‑interview**. |
| Everything shows *unavailable* | Gateway unreachable or Z‑Wave driver stopped. Check the **Gateway** device's diagnostics / **Z‑Wave driver** sensor; try **Restart Z‑Wave driver**. |
| Can't add the integration | Wrong host or credentials; confirm the gateway web UI opens at that address and the login works. |
| HomeKit can't find HA | HA not reachable via mDNS — put the HA host on bridged/real networking, not NAT. |

---

## Development

```sh
python -m pip install -r requirements-dev.txt
pytest          # pure-unit tests for the API client, value mapper, WS parser, etc.
```

The pure logic (no Home Assistant import needed) is unit‑tested. Full
Home‑Assistant component tests use `pytest-homeassistant-custom-component` and
belong in CI / a real HA environment.

---

## Trademarks

“VIDA”, “Fermax”, “Dusun”, “Philio”, “Z‑Wave” and related marks belong to their
respective owners. Brand images under `custom_components/vida/brand/` are used
only to identify the integration in the Home Assistant UI and imply no
affiliation or endorsement.
