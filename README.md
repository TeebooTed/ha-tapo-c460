<p align="center"><img src="custom_components/tapo_c460/brand/icon.png" alt="nDescc" width="96"></p>

# Tapo C460 for Home Assistant

**nDescc is a project of TeebooTed.**

[![Validate](https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/validate.yml/badge.svg)](https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/validate.yml)
[![Tests](https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/tests.yml/badge.svg)](https://github.com/TeebooTed/ha-tapo-c460/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A custom integration for TP-Link's battery/solar Tapo C460. The camera has no RTSP or ONVIF, so this integration talks to it the way the Tapo app does: over its local API (port 443) and its media port (8800). Nothing goes through TP-Link's cloud.

What you get:

| Entity | What it does |
|---|---|
| `camera.<name>` | **Live view** (native WebRTC, video + audio) and a cached still image |
| `event.<name>_detection` | Fires once per detection (`person`, `motion`, `vehicle`, `pet`, `detection`). Every one shows in the **Logbook** and History |
| `binary_sensor.<name>_motion` | On for 60 s after any detection |
| `binary_sensor.<name>_person` | On for 60 s after a person detection |
| `sensor.<name>_battery` | Battery % |
| `sensor.<name>_charging` | Charging state from the solar panel |
| `sensor.<name>_last_detection` / `_last_detection_type` | When and what |
| `button.<name>_refresh_snapshot` | Grab a new still now |
| `button.<name>_check_for_detections` | Check the camera now |

It also fires a `tapo_c460_event` on the event bus for each detection, and can send a phone notification with the picture by itself (see Options).

## Before you install

1. **Fixed IP.** Give the camera a DHCP reservation in your router.
2. **Third-Party Compatibility.** In the Tapo app, turn it on: *Me > Tapo Lab* (or *Third-Party Services*) *> Third-Party Compatibility*.
3. **microSD card.** Detections are read from the camera's recording index, so the camera needs a card and detection recording turned on. Without a card, live view and battery still work but no detections arrive.
4. **Your TP-Link account password** (the one for the Tapo app). There is no separate camera account on battery models.

## Install

**Marketplace (Home Assistant 2026.11 and newer, which has HACS built in):** go to *Settings > Marketplace*, select **Add from link**, and enter `https://github.com/TeebooTed/ha-tapo-c460`. Then open **Tapo C460** and select *Install*. Adding a custom repository this way requires connecting a GitHub account. See the [2026.11 release notes](https://www.home-assistant.io/blog/2026/11/04/release-202611/).

**HACS (installed as a custom integration on older versions):** HACS > ⋮ > Custom repositories > add this repo as *Integration*, install **Tapo C460**, restart Home Assistant.

**Manual:** copy `custom_components/tapo_c460` into your `config/custom_components/` folder and restart.

Then: *Settings > Devices & services > Add integration > Tapo C460*. Enter the IP and password. If it can't connect, the camera is probably asleep: open its live view in the Tapo app once, then try again.

Requires Home Assistant 2025.4 or newer. Live view needs `ffmpeg`, which Home Assistant OS and the Container image already include.

## Options

*Settings > Devices & services > Tapo C460 > Configure*

- **Detection check interval** (default 60 s, min 15 s). The camera doesn't push events to third parties, so Home Assistant asks it. This is your worst-case alert delay. Shorter is faster but wakes the camera more.
- **Battery/status check interval** (default 15 min).
- **Reuse a still image for up to** (default 10 min). Dashboards asking for pictures won't wake the camera more often than this.
- **Pause background checks below** (default 20 %). Below this level, and only when not charging, detection checks happen only with the status check. Live view and buttons still work.
- **Grab a picture for each detection** (on). Uses the thumbnail the camera saved for that clip, or a live still if there isn't one.
- **Send notifications with**: pick a `notify.mobile_app_…` service and which detection types to notify for. The notification includes the detection picture.

## Automation example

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

## Push-triggered checks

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

Set `local_only: false` only if the phone has to reach Home Assistant from outside your home network, for example over a VPN such as Tailscale.

## Things to know

- **Alerts are polled, not instant.** Expect a delay of up to the check interval. The camera only notices motion when its PIR sensor wakes it, same as in the Tapo app.
- **A check right after motion can miss the clip.** In one test, *Check for detections* was pressed about 6–7 s after a motion event and found nothing new. The next scheduled check, about 1 min 47 s after the event, found it (type `person`). The clip probably isn't in the camera's recording index yet that soon after the event. Each check looks back 3 × the detection interval + 300 s, so a clip that shows up late is still picked up by a later check. If you trigger a check from an automation, wait about 60 s first (see *Push-triggered checks* below). One event isn't proof, so adjust the delay if needed.
- **Live view wakes the camera** and uses battery while open. Close the stream when you're done.
- **Remote live view.** On your home network it just works. From outside (e.g. Nabu Casa or a reverse proxy), WebRTC may need a TURN server. Home Assistant's configured STUN/TURN servers are passed through automatically.
- **Detection types.** The camera reports a number per detection. Only `6 = person` is confirmed by other Tapo users. `2 = motion` was a guess, but it was also seen for a real motion event on firmware 1.2.2 (Build 260416): the Tapo app notification for that event said "Motion Detected". Anything else is reported as `detection`, and Home Assistant's log shows a line like `Unmapped alarm_type 9 …` the first time it sees a new number. The *Last detection type* sensor lists unmapped numbers too. Walk in front of the camera, note the number, and add it to `ALARM_TYPE_MAP` in `const.py`.
- **Battery field names** differ between firmware versions. If the battery sensor stays *unknown*, open its attributes: `raw_status` shows what the camera sent, and the key names can be added in `coordinator.py`.
- **Charging sensor.** On firmware 1.2.2 the C460 reports the charging state as `battery_charging` (for example `"NORMAL"`) and the power source as `power_mode` (`"SOLAR"`), inside the battery status reply. `battery_charging` is in `CHARGING_KEYS` in `coordinator.py`, and the *Charging* sensor shows the camera's value as-is. The meaning of `NORMAL` isn't documented, so it isn't translated into charging or not charging. The low-battery pause only treats values like `charging`, `on` or `true` as charging, so with `NORMAL` it relies on the battery percentage alone.
- Too many wrong passwords and the camera locks logins for about 30 minutes.
- **Alongside the core TP-Link integration.** The integration can run next to Home Assistant's built-in TP-Link Smart Home integration on the same camera. In one test no login or session conflicts appeared in the log. Both integrations contact the camera, though, so both can wake it and use battery.

## Supported devices and firmware

| Model | Hardware | Firmware | Tested by | Live view | Detections | Battery | Charging |
|---|---|---|---|---|---|---|---|
| Tapo C460 (battery/solar) | 1.0 | 1.2.2 Build 260416 | Maintainer, Home Assistant 2026.11.3 | Yes | Yes (from the microSD recording index) | Yes | Yes (`battery_charging`; value `NORMAL` not yet interpreted) |

Other firmware versions and similar battery cameras haven't been tested. Reports are welcome (see *Contributing*).

## Battery impact

The C460 sleeps to save power. It doesn't push detections to third parties, so this integration asks it on a schedule, and **every check, snapshot or live view wakes the camera**.

- Longer **Detection check interval** = fewer wake-ups, but a longer worst-case alert delay. The default is 60 s (minimum 15 s).
- The **Battery/status check interval** (default 15 min) is the only background check that reads the battery.
- **Pause background checks below** stops background detection checks at low battery (unless charging).
- **Push-triggered checks** (above) let you keep the scheduled interval long and still check soon after a real Tapo alert reaches Home Assistant.
- Running the core TP-Link integration on the same camera adds its own traffic to the camera.
- Measured battery drain over time isn't published yet.

## Troubleshooting

| Problem | What to try |
|---|---|
| Can't connect while adding the camera | The camera may be asleep. Open its live view in the Tapo app once, then try again. Check the IP address and that Third-Party Compatibility is on. |
| "Temporary Suspension" / locked out | Too many wrong or repeated logins lock the camera for about 30 minutes. Wait, and double-check the TP-Link account password before trying again. |
| No detection events | Make sure a microSD card is inserted and detection recording is on. See *Before you install*. |
| A check right after motion finds nothing | The clip may not be in the recording index yet. Wait about 60 s before a triggered check (see *Push-triggered checks*). |
| Battery sensor is *unknown* | Open its attributes and look at `raw_status`; see *Battery field names* under *Things to know*. |
| Live view doesn't load from outside your network | WebRTC may need a TURN server; see *Remote live view*. |

For other problems, [open an issue](https://github.com/TeebooTed/ha-tapo-c460/issues). Please remove passwords, IP addresses, MAC addresses and webhook IDs from logs and screenshots first.

## Contributing

- Run the tests: see *Tests* below.
- Bug reports and firmware reports: [open an issue](https://github.com/TeebooTed/ha-tapo-c460/issues) with the camera model, hardware and firmware version, and Home Assistant version.
- Unmapped detection numbers: if the log shows `Unmapped alarm_type N`, report the number, the firmware and what the Tapo app said about that event, so it can be added to `ALARM_TYPE_MAP`.
- Pull requests are welcome. Please add or update tests for behaviour changes.

## AI assistance

<!-- TODO: maintainer to reword -->
Built with AI assistance and tested on real hardware by the maintainer.

## How it works

- Login and polling: [`pytapo`](https://github.com/JurajNyiri/pytapo) (`getBasicInfo`, `getBatteryStatus`, `getEvents`).
- Live view: `pytapo`'s native WebRTC session reads the camera's proprietary stream on port 8800 and hands it to the browser through Home Assistant's camera WebRTC API.
- Stills: `pytapo`'s snapshot request on the media port (a JPEG straight from the camera, no ffmpeg).

## Tests

```
pip install pytest-homeassistant-custom-component "pytapo[webrtc]==3.4.43" PyTurboJPEG
pytest
```

The tests use a fake camera. They cover setup, the config flow, de-duplication, unknown detection types, notifications, still-image caching, low-battery behaviour and the WebRTC signalling.

## License

MIT. See [LICENSE](LICENSE). This integration uses [`pytapo`](https://github.com/JurajNyiri/pytapo) (MIT) by JurajNyiri.
