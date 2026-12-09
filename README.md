<p align="center"><img src="docs/assets/banner.png" alt="Tapo C460 banner" width="100%"></p>

<h1 align="center">Tapo C460 for Home Assistant</h1>

<p align="center"><strong>Local control, live view and detection events for the battery/solar TP-Link Tapo C460, with no cloud and no RTSP.</strong></p>

<p align="center">nDescc is a project of TeebooTed.</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/TeebooTed/ha-tapo-c460"></a>
  <a href="https://github.com/TeebooTed/ha-tapo-c460/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/TeebooTed/ha-tapo-c460"></a>
  <a href="custom_components/tapo_c460"><img alt="Language: Python" src="https://img.shields.io/github/languages/top/TeebooTed/ha-tapo-c460?logo=python&amp;logoColor=white"></a>
  <a href="https://hacs.xyz/docs/faq/custom_repositories/"><img alt="HACS: Custom repository" src="https://img.shields.io/badge/HACS-Custom%20repository-41BDF5?logo=homeassistantcommunitystore&amp;logoColor=white"></a>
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
| `event.<name>_detection` | Fires once per detection (`person`, `motion`, `vehicle`, `pet`, `detection`). Every one shows in the **Logbook** and History |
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

### Install

**Option 1: HACS custom repository**

1. In Home Assistant, open **HACS**.
2. Open the menu (⋮) in the top right and choose **Custom repositories**.
3. Paste `https://github.com/TeebooTed/ha-tapo-c460` as the repository and choose **Integration** as the type, then select **Add**.
4. Find **Tapo C460** in HACS, select it and download it.
5. Restart Home Assistant.

**Option 2: Home Assistant Marketplace (Home Assistant 2026.11 and newer, which has HACS built in):** go to *Settings > Marketplace*, select **Add from link**, and enter `https://github.com/TeebooTed/ha-tapo-c460`. Then open **Tapo C460** and select *Install*. Adding a custom repository this way requires connecting a GitHub account. See the [2026.11 release notes](https://www.home-assistant.io/blog/2026/11/04/release-202611/).

**Option 3: Manual**

1. Download this repository (or the [latest release](https://github.com/TeebooTed/ha-tapo-c460/releases/latest)).
2. Copy the `custom_components/tapo_c460` folder into the `custom_components` folder of your Home Assistant configuration directory.
3. Restart Home Assistant.

### Add the camera

Go to *Settings > Devices & services > Add integration > Tapo C460*. Enter the camera's IP address and your TP-Link account password. If it can't connect, the camera is probably asleep: open its live view in the Tapo app once, then try again.

## Configuration

Open *Settings > Devices & services > Tapo C460 > ⚙ (Configure)*. Settings are grouped into sections, each with a short explanation under every field. Changes take effect immediately. Only changing the live view method or the local feed restarts the integration.

**Detections**

- **Check for detections every** (default 60 s, minimum 15 s). The camera doesn't push events to third parties, so Home Assistant asks it. This is your worst-case alert delay. Shorter is faster but wakes the camera more.
- **Keep motion sensors on for** (default 60 s).
- **Save a picture of each detection** (on). Uses the thumbnail the camera saved for that clip, or a live still if there isn't one.

**Phone notifications**

- **Send notifications** (on). Also a switch on the device page, to pause alerts while you're home.
- **Notify with**: pick your phone's `notify.mobile_app_…` action. Leave it empty to send none.
- **Notify for**: which detection types send a notification. The notification includes the detection picture.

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

**Other places to change things**

- **Changed IP address or TP-Link password?** Use *⋮ > Reconfigure* on the integration's entry. Settings, entities and history are kept, and it checks that the same camera answers.
- **Something not working?** *⋮ > Download diagnostics* gives a file with the camera's replies (battery fields, detection numbers, live feed state), with passwords and MAC addresses removed. Attach it to an issue.

## Usage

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
- **Automations:** a `tapo_c460_clip_saved` event fires for each copy, with `path`, `thumbnail`, `detection_type`, `start` and `duration`.

For a NAS, add it first under *Settings > System > Storage > Add network storage* (usage: Media).

### Repairs

Problems that need your attention appear under *Settings > System > Repairs*, with what to check. Each clears by itself once the problem is gone:

- **microSD card problem**: the card is missing, unformatted or failing. Detections come from the card, so none arrive until it's fixed.
- **Logins temporarily blocked**: too many wrong passwords. The camera unblocks itself after about 30 minutes.
- **Camera not answering**: no answer for 2 hours (flat battery, out of Wi-Fi range, or a new IP address).
- **Can't save detection clips**: the clip folder isn't writable, for example the NAS is offline.

### Automation example

If you'd rather build your own notifications instead of using the option:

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
- Stills: `pytapo`'s snapshot request on the media port (a JPEG straight from the camera, no ffmpeg).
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
│   ├── controls.py        # Camera settings exposed as entities
│   ├── issues.py          # Repairs entries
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
├── tests/                 # Pytest suite using a fake camera
├── .github/workflows/     # HACS/hassfest validation and test workflows
├── hacs.json              # HACS metadata (minimum Home Assistant version)
├── pytest.ini
├── LICENSE
└── README.md
```

## Good to know

- **Alerts are polled, not instant.** Expect a delay of up to the check interval. The camera only notices motion when its PIR sensor wakes it, same as in the Tapo app.
- **A check right after motion can miss the clip.** In one test, *Check for detections* was pressed about 6–7 s after a motion event and found nothing new. The next scheduled check, about 1 min 47 s after the event, found it (type `person`). The clip probably isn't in the camera's recording index yet that soon after the event. Each check looks back 3 × the detection interval + 300 s, so a clip that shows up late is still picked up by a later check. If you trigger a check from an automation, wait about 60 s first (see *Push-triggered checks* below). One event isn't proof, so adjust the delay if needed.
- **Live view wakes the camera** and uses battery while open. Close the stream when you're done.
- **Remote live view.** On your home network it just works. From outside (e.g. Nabu Casa or a reverse proxy), Direct WebRTC may need a TURN server; Home Assistant's configured STUN/TURN servers are passed through automatically. If it still won't connect, switch the live view method to *Home Assistant streaming*.
- **Detection types.** The camera reports a number per detection. `2 = motion` and `6 = person` are both confirmed by real events on firmware 1.2.2 (Build 260416), from samples collected Dec 7–8, 2026. No unmapped numbers were seen in those samples. Both are in `ALARM_TYPE_MAP`. Anything else is reported as `detection`, and Home Assistant's log shows a line like `Unmapped alarm_type 9 …` the first time it sees a new number. The *Last detection type* sensor lists unmapped numbers too. Walk in front of the camera, note the number, and add it to `ALARM_TYPE_MAP` in `const.py`.
- **Battery field names** differ between firmware versions. If the battery sensor stays *unknown*, open its attributes: `raw_status` shows what the camera sent, and the key names can be added in `coordinator.py`.
- **Charging sensor.** On firmware 1.2.2 the C460 reports the charging state as `battery_charging` (for example `"NORMAL"`) and the power source as `power_mode` (`"SOLAR"`), inside the battery status reply. `battery_charging` is in `CHARGING_KEYS` in `coordinator.py`, and the *Charging* sensor shows the camera's value as-is. The meaning of `NORMAL` isn't documented, so it isn't translated into charging or not charging. The low-battery pause only treats values like `charging`, `on` or `true` as charging, so with `NORMAL` it relies on the battery percentage alone.
- Too many wrong passwords and the camera locks logins for about 30 minutes.
- **Alongside the core TP-Link integration.** The integration can run next to Home Assistant's built-in TP-Link Smart Home integration on the same camera. In one test no login or session conflicts appeared in the log. Both integrations contact the camera, though, so both can wake it and use battery.

### Supported devices and firmware

| Model | Hardware | Firmware | Tested by | Live view | Detections | Battery | Charging |
|---|---|---|---|---|---|---|---|
| Tapo C460 (battery/solar) | 1.0 | 1.2.2 Build 260416 | Maintainer, Home Assistant 2026.11.3 | Yes | Yes (from the microSD recording index) | Yes | Yes (`battery_charging`; value `NORMAL` not yet interpreted) |

Version 0.4.0 features (camera controls, saving detection clips, Repairs) were tested against a simulated camera only; real-camera reports are welcome. Other firmware versions and similar battery cameras haven't been tested. Reports are welcome (see *Contributing*).

### Battery impact

The C460 sleeps to save power. It doesn't push detections to third parties, so this integration asks it on a schedule, and **every check, snapshot or live view wakes the camera**.

- Longer **Detection check interval** = fewer wake-ups, but a longer worst-case alert delay. The default is 60 s (minimum 15 s).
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

The tests use a fake camera. They cover setup, the config, reconfigure and settings flows, settings applied without a reload, the dashboard controls, de-duplication, unknown detection types, notifications, still-image caching, low-battery behaviour, the WebRTC signalling, both live view modes, the local feed (login required, shared between readers, closed when idle), diagnostics, the camera controls (only supported ones created, changes sent to the camera), the microSD sensor, every Repairs entry, and saving detection clips (download, thumbnail, loop limit that leaves other files alone).

Two GitHub Actions workflows run on the repository: **Tests** (the pytest suite) and **Validate** (integration validation). Their status badges are at the top of this page.

## Roadmap

There are no open issues or TODO markers in the repository. These known gaps are documented in this README and are the natural next steps:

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
