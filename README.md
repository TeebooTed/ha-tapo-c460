<p align="center"><img src="docs/assets/banner.png" alt="Tapo C460 banner" width="100%"></p>

<h1 align="center">Tapo C460 for Home Assistant</h1>

<p align="center"><strong>Local control, live view and detection events for the battery/solar TP-Link Tapo C460, with no cloud and no RTSP.</strong></p>

<p align="center">A project of nDessk</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/TeebooTed/ha-tapo-c460"></a>
  <a href="https://github.com/TeebooTed/ha-tapo-c460/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/TeebooTed/ha-tapo-c460"></a>
  <a href="custom_components/tapo_c460"><img alt="Language: Python" src="https://img.shields.io/github/languages/top/TeebooTed/ha-tapo-c460?logo=python&amp;logoColor=white"></a>
  <a href="https://github.com/hacs/default"><img alt="HACS: Default" src="https://img.shields.io/badge/HACS-Default-41BDF5?logo=homeassistantcommunitystore&amp;logoColor=white"></a>
  <a href="https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/validate.yml"><img alt="Validate" src="https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/validate.yml/badge.svg"></a>
  <a href="https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/tests.yml/badge.svg"></a>
</p>

**Contents:** [Overview](#overview) · [Features](#features) · [Quick start](#quick-start) · [Configuration](#configuration) · [Usage](#usage) · [How it works](#how-it-works) · [Project structure](#project-structure) · [Good to know](#good-to-know) · [Development](#development) · [Roadmap](#roadmap) · [Contributing](#contributing) · [License](#license) · [Acknowledgements](#acknowledgements)

## Overview

This is a custom Home Assistant integration for TP-Link's battery/solar Tapo C460. The camera has no RTSP or ONVIF, so this integration talks to it the way the Tapo app does: over its local API (port 443) and its media port (8800). Nothing goes through TP-Link's cloud.

Because the camera sleeps to save power, the integration is built around that: it asks the camera for detections on a schedule you control, only opens the video stream while something is watching, and only creates the controls your camera firmware supports. See [Battery impact](#battery-impact).

## Features

- **Live view** with video and audio, two playback methods, HD or VGA quality, and a cached still image.
- **Detection events** (`person`, `motion`, `vehicle`, `pet`, `detection`) in the Logbook and History, plus a `tapo_c460_event` on the Home Assistant event bus.
- **Phone notifications with the detection picture**, built in, with a choice of detection types.
- **Battery and charging sensors**, and a battery saver that slows background checks when the battery is low.
- **Camera controls** as entities: privacy mode, siren, spotlight, detection types, motion sensor sensitivity and night vision.
- **Optional saving of detection clips** from the camera's microSD card to a folder such as a NAS, with loop-style cleanup.
- **microSD status** and **Repairs** entries that explain what to fix.
- **Diagnostics download** with passwords and MAC addresses removed.

### Entities

| Entity | What it does |
|---|---|
| `camera.<name>` | **Live view** (video + audio) and a cached still image. Also a local video feed for `camera.record` and other Home Assistant stream features |
| `event.<name>_detection` | Fires once per detection (`person`, `motion`, `vehicle`, `pet`, `detection`). Attributes include `labels` (all types in the event, e.g. person + motion) and the raw `events_1` bitfield. Every one shows in the **Logbook** and History |
| `binary_sensor.<name>_motion` | On for 60 s after any detection |
| `binary_sensor.<name>_person` | On for 60 s after a person detection |
| `sensor.<name>_battery` | Battery % |
| `sensor.<name>_charging` | Charging state from the solar panel |
| `sensor.<name>_last_detection` / `_last_detection_type` | When and what |
| `button.<name>_refresh_snapshot` | Grab a new still now |
| `button.<name>_check_for_detections` | Check the camera now |
| `switch.<name>_notifications` | Pause or resume the integration's phone notifications |
| `select.<name>_live_view_quality` | HD or VGA |
| `number.<name>_detection_check_interval` | How often to check for detections |
| `number.<name>_battery_saver_below` | Battery level at which background checks slow down |
| `sensor.<name>_microsd_card` | Card status (`normal`, `offline`, ...) with total and free space |
| Camera controls | Privacy mode, siren, spotlight, detection types, motion sensor sensitivity, night vision. See *Camera controls* |
| `sensor.<name>_last_saved_clip` / `_saved_footage` | Only when *Save detection clips* is on. See *Saving detection clips* |
| `select.<name>_mode` | Home / Away / Night / Off. See [Modes](#modes) |
| `sensor.<name>_battery_use_per_day`, `_solar_charge_per_day`, `_battery_days_left_without_sun` | See [Battery and solar insight](#battery-and-solar-insight) |
| `sensor.<name>_wi_fi_signal` | Wi-Fi signal in dBm, if the camera reports it |

The notification, quality, interval and battery saver controls are integration settings you can also change from a dashboard. They appear under *Configuration* on the device page and take effect immediately.

It also fires a `tapo_c460_event` on the event bus for each detection, and can send a phone notification with the picture by itself (see [Configuration](#configuration)).

## Quick start

### Requirements

- Home Assistant 2025.4 or newer (from `hacs.json`).
- A Tapo C460 battery/solar camera on your local network.
- `ffmpeg` for live view. Home Assistant OS and the Container image already include it.
- The [`pytapo`](https://github.com/JurajNyiri/pytapo) library (`pytapo[webrtc]==3.4.43`), which Home Assistant installs automatically from the integration manifest.

### Before you install

1. **Fixed IP.** Give the camera a DHCP reservation in your router.
2. **Third-Party Compatibility.** In the Tapo app, turn it on: *Me > Tapo Lab* (or *Third-Party Services*) *> Third-Party Compatibility*.
3. **microSD card.** Detections are read from the camera's recording index, so the camera needs a card and detection recording turned on. Without a card, live view and battery still work but no detections arrive.
4. **Your TP-Link account password** (the one for the Tapo app). There is no separate camera account on battery models.

<!-- ha-marketplace:exclude-start -->
### Install

This integration is in the [default HACS repository list](https://github.com/hacs/default). Search for **Tapo C460 by nDessk** in HACS or the Home Assistant Marketplace. The button opens it in HACS, or in the Marketplace on Home Assistant 2026.11 and newer.

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=TeebooTed&repository=ha-tapo-c460&category=integration)

**HACS**

1. In Home Assistant, open **HACS**.
2. Search for **Tapo C460 by nDessk**, open it and download it.
3. Restart Home Assistant.
4. Add it under *Settings > Devices & services*. See [Add the camera](#add-the-camera).

**Home Assistant Marketplace** (Home Assistant 2026.11 and newer, which has HACS built in)

1. Go to *Settings > Marketplace*.
2. Search for **Tapo C460 by nDessk**, open it and select *Install*. Setup starts from there.
3. If setup doesn't open, add it under *Settings > Devices & services*. See [Add the camera](#add-the-camera).

**Custom repository** (a pre-release, or if you don't see it in the list yet)

1. In Home Assistant, open **HACS**.
2. Open the menu (⋮) in the top right and choose **Custom repositories**.
3. Paste `https://github.com/TeebooTed/ha-tapo-c460` as the repository and choose **Integration** as the type, then select **Add**.
4. Find **Tapo C460 by nDessk** in HACS, select it and download it.
5. Restart Home Assistant.

On Home Assistant 2026.11 and newer, the same fallback is *Settings > Marketplace*: select **Add from link**, enter `https://github.com/TeebooTed/ha-tapo-c460`, then open **Tapo C460 by nDessk** and select *Install*. Adding a repository from a link requires connecting a GitHub account. See the [2026.11 release notes](https://www.home-assistant.io/blog/2026/11/04/release-202611/).

**Manual**

1. Download this repository (or the [latest release](https://github.com/TeebooTed/ha-tapo-c460/releases/latest)).
2. Copy the `custom_components/tapo_c460` folder into the `custom_components` folder of your Home Assistant configuration directory.
3. Restart Home Assistant.

<!-- ha-marketplace:exclude-end -->

### Add the camera

Home Assistant usually finds the camera by itself and shows **Tapo camera found** under *Settings > Devices & services*; select *Add* and enter your password. If it doesn't, go to *Settings > Devices & services > Add integration > Tapo C460*. Enter the camera's IP address and your TP-Link account password. If it can't connect, the camera is probably asleep: open its live view in the Tapo app once, then try again.

## Configuration

Open *Settings > Devices & services > Tapo C460 > ⚙ (Configure)*. Settings are grouped into sections, each with a short explanation under every field. Changes take effect immediately. Only changing the live view method or the local feed restarts the integration.

**Detections**

- **Check for detections every** (default 60 s, minimum 15 s). The camera doesn't push events to third parties, so Home Assistant polls it. Your alert delay is roughly this interval, sometimes a little more because the camera only exposes a detection once it has finished writing the clip. If you use Modes, the active mode's interval overrides this value. Shorter is faster but wakes the camera more.
- **Keep motion sensors on for** (default 60 s).
- **Save a picture of each detection** (on). Uses the thumbnail the camera saved for that clip, or a live still if there isn't one.

**Phone notifications**

- **Send notifications** (on). Also a switch on the device page, to pause alerts while you're home.
- **Notify with**: pick your phone's `notify.mobile_app_…` action. Leave it empty to send none.
- **Notify for**: which detection types send a notification. The notification includes the detection picture.
- **Wait between notifications** (default 60 s). Detections within this time after a notification don't notify you again (they're still logged).
- **Add buttons to notifications** (on). See [Notifications](#notifications).

**Modes** (see [Modes](#modes))

- **Follow these people** (optional), **Night starts** / **Night ends**.
- For Home, Away and Night: **notifications**, **privacy mode**, and **check every**.

**Live view** (see *Live view* below)

- **Live view method**: *Direct* (default) or *Home Assistant streaming*.
- **Quality**: HD or VGA.
- **Share the video with other Home Assistant features** (on).

**Save detection clips** (collapsed until turned on; see *Saving detection clips*)

- **Save a copy of each detection clip** (off).
- **Clip folder**: for example `/media/nas/tapo_c460`.
- **Keep at most** (default 60 min) and **Also delete clips older than** (off).

**Battery saving** (collapsed by default)

- **Read battery and charging every** (default 15 min).
- **Battery saver below** (default 20 %). Below this level, and only while not charging, detection checks happen only with the battery reading. Live view and buttons still work.
- **Reuse a still image for up to** (default 10 min). Dashboards showing the camera picture won't wake it more often than this.

**Event log** (collapsed until turned on; see [Event log](#event-log))

- **Write an event log** (off).
- **Log folder**: for example `/media/tapo_c460_logs`.
- **Keep logs for** (default 14 days).

**Other places to change things**

- **Camera got a new IP address?** Home Assistant notices on its own (from your network's DHCP) and updates it. **Changed your TP-Link password,** or the address wasn't picked up? Use *⋮ > Reconfigure* on the integration's entry. Settings, entities and history are kept, and it checks that the same camera answers.
- **Something not working?** *⋮ > Download diagnostics* gives a file with the camera's replies (battery fields, detection numbers, live feed state), with passwords and MAC addresses removed. Attach it to an issue.

## Usage

### Notifications

Pick your phone under *Phone notifications* in the integration's settings and you'll get a notification with the detection picture. Two things keep them useful:

- **Wait between notifications** (default 60 s) stops a burst of alerts when someone walks back and forth.
- **Buttons on the notification** (Home Assistant phone app): **View live** opens the camera, **Sound siren** sounds it (if your camera has one), **Pause alerts 1 h** silences alerts for an hour. The pause shows as `paused_until` on the *Notifications* switch, and turning the switch on again ends it.

### Modes

The **Mode** control on the device page switches the camera between **Home**, **Away** and **Night**. Each mode works like a scene: it sets, once, whether you get notifications, whether privacy mode is on, and how often the camera is checked for detections. You can still change any of those by hand afterwards; the next mode change sets them again. **Off** leaves everything as it is.

| | Notifications | Privacy mode | Check every |
|---|---|---|---|
| Home (default) | off | off | 2 min |
| Away (default) | on | off | 2 min |
| Night (default) | on | off | 60 s |

Change these in the *Modes* section of the integration's settings (see [Configuration](#configuration)). A mode's check interval is your alert delay while it's active (plus a little, as noted above), so the defaults mean roughly a 1-2 minute delay. Tighten a mode's interval for faster alerts at some battery cost, or loosen it to save battery. A mode only applies once you pick it with the **Mode** control or let the camera follow people; until then, the **Check for detections every** setting (default 60 s) is used.

**Switch automatically:** choose people (or device trackers, zones, occupancy sensors) under *Follow these people*. The camera goes to Away when none of them is home, otherwise Home, or Night between the night times. To keep several cameras in the same mode, including a Kasa EC70, use the *keep modes in sync* blueprint below.

### Battery and solar insight

Every battery reading is kept for 14 days (in Home Assistant's storage, so it survives restarts). From it the integration works out:

- **Battery use per day**: how much the battery drops per day, on average over the last week.
- **Solar charge per day**: how much the panel puts back per day. The `net_per_day` attribute is the difference: negative means the camera is slowly running down.
- **Battery days left without sun**: the current level divided by the daily use.

They need about 12 hours of readings before they show a value. Useful in winter, and for checking whether a shorter check interval or saving clips is sustainable.

### Live view

The camera only wakes for live view while someone is watching. There are two ways to play it:

| Live view method | How it works | Best for |
|---|---|---|
| **Direct** (default) | The integration answers the browser's WebRTC request itself, straight from the camera. | Fastest start on your home network |
| **Home Assistant streaming** | Home Assistant's built-in go2rtc plays the integration's local feed. | Remote access (Nabu Casa, reverse proxy), and if Direct won't connect on some device |

**The local feed.** In both modes the integration also offers the camera's video as a local stream (H.264 + AAC) inside Home Assistant. Home Assistant uses it for HLS playback, for `camera.record`, and in *Home Assistant streaming* mode for WebRTC. It opens the camera only while something reads it, several readers share one camera session, and it closes about 10 s after the last reader leaves. It requires a Home Assistant login: Home Assistant's own stream reader gets a signed link.

Record a clip from the live stream:

```yaml
action: camera.record
target:
  entity_id: camera.backyard
data:
  filename: /media/backyard_{{ now().strftime('%Y%m%d_%H%M%S') }}.mp4
  duration: 20
```

Don't turn on **Preload stream** in the camera entity's settings. It keeps the stream open all the time, which keeps the camera awake and drains the battery. For the same reason, don't add the C460 to 24/7 video software such as Frigate.

### Camera controls

The camera's own settings appear as entities, so you can change them from a dashboard or an automation instead of the Tapo app:

| Entity | What it does |
|---|---|
| `switch.<name>_privacy_mode` | Covers the lens: no video, no detections. Handy when you're home |
| `siren.<name>_siren` | Sounds the camera's siren. The camera stops it after its own alarm duration; Home Assistant shows it as off after 60 s |
| `switch.<name>_spotlight` | Turns the spotlight on and off |
| `switch.<name>_motion_detection`, `_person_detection`, `_vehicle_detection`, `_pet_detection` | Which detections the camera records and reports |
| `number.<name>_motion_sensor_sensitivity` | The motion (PIR) sensor's sensitivity, 10–100 |
| `select.<name>_night_vision` | Infrared (black and white), full color (spotlight), or smart (color when motion is detected) |

Battery firmware doesn't support every command, so the integration tries each one at start-up and **only creates the controls your camera answers**. Their states are re-read with the battery reading (every 15 minutes by default), so they don't wake the camera more often. Changing one wakes the camera once.

### Saving detection clips

The camera records a clip to its microSD card for every detection. Turn on *Save detection clips* and the integration copies each one to a folder, such as your NAS. You keep the footage even if the camera or its card is stolen, and the clips show up under **Media > My media** next to your other cameras.

- **When:** a minute or two after the detection, once the camera has finished the clip. If it isn't ready yet, the integration tries again (after about 4, 10 and 30 minutes).
- **Where:** `<folder>/YYYY-MM-DD/HH-MM-SS.mp4`, with the detection's picture beside it as `.jpg`.
- **How much:** the folder works as a loop. Once it holds more than *Keep at most* (default 60 minutes), the oldest clips are deleted. Only files the integration saved are ever deleted.
- **Battery:** each copy wakes the camera for a few seconds (the camera sends the clip at about 10× real time). Copies are skipped while the battery saver is active.
- **Browsing:** *Media > Tapo C460 clips* lists them by camera, then **By day** or **By type** (People, Vehicles, Pets, ...), with the detection picture as a thumbnail. The clip folder must be inside a media folder such as `/media`.
- **Automations:** a `tapo_c460_clip_saved` event fires for each copy, with `path`, `thumbnail`, `detection_type`, `start` and `duration`.

For a NAS, add it first under *Settings > System > Storage > Add network storage* (usage: Media).

### Event log

Turn on *Event log* (under **Settings**, off by default) to write a row to a CSV file for every detection and every saved clip. It's meant for tuning and analysis: reviewing what the camera reported over days or weeks, or charting it in a spreadsheet.

- **Where:** one file per day, `<folder>/tapo_c460_events_YYYY-MM-DD.csv`. Use an absolute path such as `/media/tapo_c460_logs`.
- **Columns:** `timestamp_local`, `timestamp_utc`, `camera`, `model`, `event_kind` (`detection` or `clip_saved`), `alarm_type`, `labels` (e.g. `motion+person`), `events_1` (the raw camera bitfield), `motion_score_pct`, `clip_file`, `clip_duration_s`, `person`, `person_confidence`, `record_lag_s`, and `raw` (the raw camera event as JSON). The Kasa EC70 integration writes the same columns, so logs from both cameras concatenate cleanly.
- **Retention:** the newest *Keep logs for* daily files are kept (default 14); older files are deleted automatically. Only files this integration wrote (`tapo_c460_events_*.csv`) are ever deleted.
- **Battery:** writing the log never contacts the camera. Rows are written from detections the integration already fetched.
- **Scope:** this logs only what the integration itself sees. It does not include phone-push labels or anything you score by hand.

### Repairs

Problems that need your attention appear under *Settings > System > Repairs*, with what to check. Each clears by itself once the problem is gone:

- **microSD card problem**: the card is missing, unformatted or failing. Detections come from the card, so none arrive until it's fixed.
- **Logins temporarily blocked**: too many wrong passwords. The camera unblocks itself after about 30 minutes.
- **Camera not answering**: no answer for 2 hours (flat battery, out of Wi-Fi range, or a new IP address).
- **Can't save detection clips**: the clip folder isn't writable, for example the NAS is offline.

### Blueprints and dashboard

Ready-made automations. Select a button to import one into Home Assistant, then fill in the form:

| Blueprint | Import |
|---|---|
| **Detection alert**: notify for chosen detection types (e.g. people only), with picture and View live button | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FTeebooTed%2Fha-tapo-c460%2Fblob%2Fmain%2Fblueprints%2Fautomation%2FTeebooTed%2Ftapo_c460_detection_alert.yaml) |
| **Check right after a Tapo app alert**: the push-triggered check below, as a form | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FTeebooTed%2Fha-tapo-c460%2Fblob%2Fmain%2Fblueprints%2Fautomation%2FTeebooTed%2Ftapo_c460_push_check.yaml) |
| **Keep camera modes in sync**: one camera's mode sets the others (works with the Kasa EC70 integration too) | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FTeebooTed%2Fha-tapo-c460%2Fblob%2Fmain%2Fblueprints%2Fautomation%2FTeebooTed%2Fcamera_modes_sync.yaml) |

**Dashboard card:** [`dashboards/tapo_c460_card.yaml`](dashboards/tapo_c460_card.yaml) is a ready card with live view, the mode, alert/privacy/siren/light buttons, battery and solar, detections and a 24-hour log. Edit a dashboard, *Add card > Manual*, paste it, and replace `backyard` with your camera's name.

### Automation example

If you'd rather write your own notification automation in YAML:

```yaml
alias: Backyard person alert
triggers:
  - trigger: state
    entity_id: event.backyard_detection
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'person' }}"
actions:
  - action: notify.mobile_app_your_phone
    data:
      title: Backyard
      message: "Person at {{ now().strftime('%H:%M') }}"
      data:
        image: /api/camera_proxy/camera.backyard
```

### Push-triggered checks

*Also available as a blueprint (above).*

The Tapo app on a phone gets a push notification for each detection. An iOS Shortcut (or similar) can forward that notification to a Home Assistant webhook, and the automation can then press *Check for detections*. That way you can keep the scheduled detection interval long to save battery and still check soon after a real event.

Give the check some time: in one test a check about 6–7 s after the event missed the clip, while a check about 1 min 47 s after it found it. The example waits 60 s before pressing the button, in a `parallel` branch so other actions aren't held up.

```yaml
alias: Front camera push check
triggers:
  - trigger: webhook
    webhook_id: YOUR_WEBHOOK_ID
    allowed_methods:
      - POST
    local_only: true
actions:
  - parallel:
      - sequence:
          - delay:
              seconds: 60
          - action: button.press
            target:
              entity_id: button.front_yard_check_for_detections
            continue_on_error: true
mode: queued
```

Set `local_only: false` only if the phone has to reach Home Assistant from outside your home network, for example over a VPN.

## How it works

- Login and polling: [`pytapo`](https://github.com/JurajNyiri/pytapo) (`getBasicInfo`, `getBatteryStatus`, `getEvents`).
- Live view (Direct): `pytapo`'s native WebRTC session reads the camera's proprietary stream on port 8800 and hands it to the browser through Home Assistant's camera WebRTC API.
- Local feed: `pytapo`'s `Streamer` reads the same stream and ffmpeg turns it into MPEG-TS (video copied, audio converted to AAC). The integration serves it at an authenticated Home Assistant URL that is the camera entity's stream source.
- Stills: the thumbnail of the latest motion recording on the camera's SD card, read through `pytapo` on the media port (a JPEG straight from the camera, no ffmpeg). The C460 does not answer the live-still request. The camera entity's `snapshot_time` attribute shows when the recording started.
- Camera controls: `pytapo`'s get/set commands (`getLensMaskConfig`, `startManualAlarm`, `getDetectionConfig`, `getPirSensitivity`, `getNightVisionModeConfig`, ...), probed once at start-up.
- Saved clips: `pytapo`'s `getRecordings` finds the clip on the card and its `Downloader` fetches it with the same request the Tapo app uses.

All camera access is local. Nothing is sent to TP-Link's cloud.

## Project structure

```text
ha-tapo-c460/
├── custom_components/tapo_c460/
│   ├── __init__.py        # Integration setup and teardown
│   ├── manifest.json      # Domain, requirements and version
│   ├── config_flow.py     # Setup, reconfigure and settings (options) flows
│   ├── coordinator.py     # Camera connection, polling and event dispatch
│   ├── camera.py          # Camera entity: live view, stills, local feed source
│   ├── live.py            # Local MPEG-TS feed served to Home Assistant
│   ├── archive.py         # Copies detection clips from the microSD card to a folder
│   ├── eventlog.py        # Optional CSV log of detections and saved clips
│   ├── controls.py        # Camera settings exposed as entities
│   ├── insight.py         # Battery and solar insight (daily use, charge, days left)
│   ├── issues.py          # Repairs entries
│   ├── media_source.py    # Media browser for saved detection clips
│   ├── modes.py           # Home / Away / Night modes, following presence
│   ├── diagnostics.py     # Diagnostics download
│   ├── event.py           # Detection event entity
│   ├── binary_sensor.py   # Motion and person sensors
│   ├── sensor.py          # Battery, charging, last detection, microSD, saved clips
│   ├── button.py          # Refresh snapshot, check for detections
│   ├── switch.py          # Notifications switch, plus camera switches defined in controls.py
│   ├── select.py          # Live view quality, plus camera selects (night vision)
│   ├── number.py          # Check interval, battery saver, plus camera numbers (sensitivity)
│   ├── siren.py           # Siren entity
│   ├── entity.py          # Shared base entity
│   ├── const.py           # Options, defaults and detection type mapping
│   ├── strings.json       # UI strings
│   ├── translations/      # English translation
│   └── brand/             # Integration icons
├── blueprints/automation/ # Ready-made automations (import buttons in this README)
├── dashboards/            # Example dashboard card
├── docs/assets/           # Banner and social preview graphics
├── tests/                 # Pytest suite using a fake camera
├── .github/workflows/     # HACS/hassfest validation and test workflows
├── hacs.json              # HACS metadata (minimum Home Assistant version)
├── pytest.ini
├── LICENSE
└── README.md
```

## Good to know

- **Alerts are polled, not instant.** Expect a delay of roughly the active check interval, occasionally a bit more because the camera exposes a detection only after it finishes writing the clip. With the default Home mode that is about 2 minutes. The camera only notices motion when its PIR sensor wakes it, same as in the Tapo app.
- **A check right after motion can miss the clip.** In one test, *Check for detections* was pressed about 6–7 s after a motion event and found nothing new. The next scheduled check, about 1 min 47 s after the event, found it (type `person`). The clip probably isn't in the camera's recording index yet that soon after the event. Each check looks back 3 × the detection interval + 300 s, so a clip that shows up late is still picked up by a later check. If you trigger a check from an automation, wait about 60 s first (see *Push-triggered checks* below). One event isn't proof, so adjust the delay if needed.
- **Live view wakes the camera** and uses battery while open. Close the stream when you're done.
- **Remote live view.** On your home network it just works. From outside (e.g. Nabu Casa or a reverse proxy), Direct WebRTC may need a TURN server; Home Assistant's configured STUN/TURN servers are passed through automatically. If it still won't connect, switch the live view method to *Home Assistant streaming*.
- **Detection types.** The camera reports a number per detection. `2 = motion` and `6 = person` are both confirmed by real events on firmware 1.2.2 (Build 260416), from samples collected Dec 7–8, 2026. No unmapped numbers were seen in those samples. Both are in `ALARM_TYPE_MAP`. Anything else is reported as `detection`, and Home Assistant's log shows a line like `Unmapped alarm_type 9 …` the first time it sees a new number. The *Last detection type* sensor lists unmapped numbers too. Walk in front of the camera, note the number, and add it to `ALARM_TYPE_MAP` in `const.py`. Since 0.5.2 the integration also reads the finer `events_1` bitfield on each detection, where `2 = motion` and `32 = person` are confirmed (`34` = both). It uses those bits for the `labels` attribute, and falls back to `alarm_type` when `events_1` is missing. Vehicle is confirmed too: `128 = vehicle`, so `130` = vehicle while moving (seen with `alarm_type` 8 on Dec 9, 2026). The pet bit isn't known yet; an unrecognised bit is logged as `Unmapped events_1 bit(s) …` so it can be added to `EVENT_BIT_MAP` in `const.py`.
- **Battery field names** differ between firmware versions. If the battery sensor stays *unknown*, open its attributes: `raw_status` shows what the camera sent, and the key names can be added in `coordinator.py`.
- **Charging sensor.** On firmware 1.2.2 the C460 reports the charging state as `battery_charging` (for example `"NORMAL"`) and the power source as `power_mode` (`"SOLAR"`), inside the battery status reply. `battery_charging` is in `CHARGING_KEYS` in `coordinator.py`, and the *Charging* sensor shows the camera's value as-is. The meaning of `NORMAL` isn't documented, so it isn't translated into charging or not charging. The low-battery pause only treats values like `charging`, `on` or `true` as charging, so with `NORMAL` it relies on the battery percentage alone.
- Too many wrong passwords and the camera locks logins for about 30 minutes.
- **Alongside the core TP-Link integration.** The integration can run next to Home Assistant's built-in TP-Link Smart Home integration on the same camera. In one test no login or session conflicts appeared in the log. Both integrations contact the camera, though, so both can wake it and use battery.

### Supported devices and firmware

| Model | Hardware | Firmware | Tested by | Live view | Detections | Battery | Charging |
|---|---|---|---|---|---|---|---|
| Tapo C460 (battery/solar) | 1.0 | 1.2.2 Build 260416 | Maintainer, Home Assistant 2026.11.3 | Yes | Yes (from the microSD recording index) | Yes | Yes (`battery_charging`; value `NORMAL` not yet interpreted) |

Features added in 0.4.0 and 0.5.0 were tested against a simulated camera only; real-camera reports are welcome. Other firmware versions and similar battery cameras haven't been tested. Reports are welcome (see *Contributing*).

### Battery impact

The C460 sleeps to save power. It doesn't push detections to third parties, so this integration asks it on a schedule, and **every check, snapshot or live view wakes the camera**.

- Longer **Detection check interval** = fewer wake-ups, but a longer alert delay. The default is 60 s (minimum 15 s), or the active mode's interval if you use Modes.
- The **Battery/status check interval** (default 15 min) is the only background check that reads the battery.
- **Battery saver below** slows background detection checks at low battery (unless charging).
- The **local feed** only opens the camera while something reads it. Don't turn on *Preload stream* for this camera.
- **Push-triggered checks** (above) let you keep the scheduled interval long and still check soon after a real Tapo alert reaches Home Assistant.
- Running the core TP-Link integration on the same camera adds its own traffic to the camera.
- **Camera controls** are read together with the battery reading, so they add no extra wake-ups. Changing one wakes the camera once.
- **Saving detection clips** wakes the camera once per detection, for a few seconds. It's skipped while the battery saver is active.
- Measured battery drain over time isn't published yet.

### Troubleshooting

| Problem | What to try |
|---|---|
| Can't connect while adding the camera | The camera may be asleep. Open its live view in the Tapo app once, then try again. Check the IP address and that Third-Party Compatibility is on. |
| "Temporary Suspension" / locked out | Too many wrong or repeated logins lock the camera for about 30 minutes. Wait, and double-check the TP-Link account password before trying again. |
| No detection events | Make sure a microSD card is inserted and detection recording is on. See *Before you install*. |
| A check right after motion finds nothing | The clip may not be in the recording index yet. Wait about 60 s before a triggered check (see *Push-triggered checks*). |
| Battery sensor is *unknown* | Open its attributes and look at `raw_status`; see *Battery field names* under *Things to know*. |
| Live view doesn't load from outside your network | Switch *Live view method* to *Home Assistant streaming*, or see *Remote live view*. |
| Camera IP or password changed | *⋮ > Reconfigure* on the integration entry. |
| A camera control is missing (e.g. no spotlight switch) | Your firmware didn't answer that command at start-up. Reload the integration while the camera is awake; *Download diagnostics* lists the supported controls. |
| Detection clips aren't being saved | Check *Settings > System > Repairs*, the `last_error` attribute of *Last saved clip*, and that the battery saver isn't active. |

For other problems, [open an issue](https://github.com/TeebooTed/ha-tapo-c460/issues). Please remove passwords, IP addresses, MAC addresses and webhook IDs from logs and screenshots first.

## Development

Install the test dependencies and run the suite:

```bash
pip install pytest-homeassistant-custom-component "pytapo[webrtc]==3.4.43" PyTurboJPEG
pytest
```

The tests use a fake camera. They cover setup, the config, reconfigure and settings flows, settings applied without a reload, the dashboard controls, de-duplication, unknown detection types, notifications, still-image caching, low-battery behaviour, the WebRTC signalling, both live view modes, the local feed (login required, shared between readers, closed when idle), diagnostics, notification cooldown, buttons and pause, modes (by hand and following presence), the battery insight maths, the Wi-Fi sensor, discovery (new camera, other TP-Link devices ignored, IP change followed), the media browser, the blueprints and dashboard example, the camera controls (only supported ones created, changes sent to the camera), the microSD sensor, every Repairs entry, and saving detection clips (download, thumbnail, loop limit that leaves other files alone).

Two GitHub Actions workflows run on the repository: **Tests** (the pytest suite) and **Validate** (integration validation). Their status badges are at the top of this page.

## Roadmap

These known gaps are documented in this README and are the natural next steps:

- Interpret the charging value `NORMAL` that firmware 1.2.2 reports (it is currently shown as-is).
- Map further detection type numbers in `ALARM_TYPE_MAP` as they are reported (only `2 = motion` and `6 = person` are mapped).
- Test camera controls and clip saving against real hardware (they have only been tested against a simulated camera so far).
- Publish measured battery drain figures.

## Contributing

- Run the tests: see *Development*.
- Bug reports and firmware reports: [open an issue](https://github.com/TeebooTed/ha-tapo-c460/issues) with the camera model, hardware and firmware version, and Home Assistant version.
- Unmapped detection numbers: if the log shows `Unmapped alarm_type N`, report the number, the firmware and what the Tapo app said about that event, so it can be added to `ALARM_TYPE_MAP`.
- Pull requests are welcome. Please add or update tests for behaviour changes.

## License

Released under the [MIT License](LICENSE).

## Acknowledgements

This integration is built on [`pytapo`](https://github.com/JurajNyiri/pytapo) (MIT) by JurajNyiri, which implements the Tapo local API. Thanks also to the [Home Assistant](https://www.home-assistant.io/) and [HACS](https://hacs.xyz/) projects.
