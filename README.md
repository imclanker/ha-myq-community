# myQ Community for Home Assistant

A Home Assistant custom integration (HACS-ready) that controls **myQ Community** gates, lobby/building doors, access panels, and smart locks using the reverse-engineered [myq-community-client](https://github.com/Jxck-S/myq-community-client) Python library, which is vendored inside the integration (`custom_components/myq_community/myqcommunity/`, MIT licensed) so no extra pip or git dependencies are needed.

> ⚠️ This is for **myQ Community** (the app residents use for apartment/community gates and access panels), **not** the consumer myQ app for personal garage door openers.

## Features

- Guided setup with email + password, including **SMS/email one-time code (MFA)** support
- Fully headless after first login: the refresh token is persisted and rotated automatically
- One **Open button** per gate/door (great for dashboards and automations)
- One **lock entity** per device (unlock/open supported; the myQ Community API has no remote close)
- One **online sensor** per device
- Multiple communities and all device families supported (routing handled by the client library)
- Adjustable polling interval (options flow)
- **Access history**: per-device *Last access* timestamp sensors and a *Snapshot* image entity showing the camera thumbnail of the latest access event
- **Activity sensor** per community: events in the last 24h plus the 20 most recent events
- **`myq_community_access` event bus feed** for automations: every newly observed unlock fires an event with `event`, `device_name`, `serial_number`, `timestamp`, `video_url`, `thumbnail_url` (camera clip/still, when the device has a camera), `community_id`, and `community_name`
- **Guest passes** (the app's Guest Pass tab): a *guest passes* sensor per community plus `create_guest_pass` / `delete_guest_pass` services
- **Community announcements** (the app's Community tab): an *announcements* sensor per community with the latest message and the full list

## Installation

### HACS (recommended)

1. In Home Assistant, open **HACS → (⋮) Custom repositories**
2. Add this repository with category **Integration**
3. Find **myQ Community** in HACS and download it
4. Restart Home Assistant

### Manual

Copy `custom_components/myq_community/` into `config/custom_components/` and restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration**
2. Search for **myQ Community**
3. Enter your myQ Community email and password
4. If your account uses MFA, enter the one-time code that was sent to you
5. Your gates, doors, and locks appear as devices with a lock entity, an Open button, and an online sensor

The first successful login stores a refresh token. Home Assistant restarts afterward are fully headless, with no password prompt and no MFA. If the token ever stops working, the integration shows a re-authentication prompt in the integration card.

### Options

- **Polling interval** (30-3600 seconds, default 120): how often device status is refreshed. Opening a device always happens immediately.

## Entities

| Platform | Entity | Purpose |
| --- | --- | --- |
| `button` | *Open* | One tap to open the gate/door (use in dashboards and automations) |
| `lock` | device | `lock.unlock` service to open; state shown best-effort |
| `binary_sensor` | *Online* | Device connectivity |
| `sensor` | *Last access* | Timestamp of the device's most recent access event, with `last_event_video_url` / `last_event_thumbnail_url` clip attributes |
| `image` | *Snapshot* | Latest camera snapshot of the device's most recent access event (attributes include `thumbnail_url` / `video_url`) |
| `sensor` | *<Community> activity* | Access events in the last 24h + 20 most recent events (each with `video_url` / `thumbnail_url` when available) |
| event bus | `myq_community_access` | Fired for every newly observed access event (automation trigger) |
| `sensor` | *<Community> guest passes* | Count of active passes; `passes` attribute lists each pass (id, name, type, status, share `url`, `entry_code`, guest name/phone, access points, recurrence) plus `max_events` |
| `sensor` | *<Community> announcements* | Count of announcements; `latest` (id/message/author/sent_date/to) and full `announcements` list |

## Services

### `myq_community.get_history`
Returns the access history — the same list the myQ app's **History** screen shows — newest first. Fields: optional `community_id` (omit for all communities) and `limit` (default 50, max 500).

Response (`response_data`): `events` — a list of `id`, `event`, `device_name`, `serial_number`, `timestamp`, `video_url`, `thumbnail_url`, `community_id`, `community_name`. Try it in **Developer Tools → Services**, or use it in a script/automation:

```yaml
action: myq_community.get_history
action_response: history
response_variable: history
data:
  limit: 20
```

`history.events` is then available as `{{ history.events }}` — e.g. build a Lovelace list from it, or notify on a specific event. Each event's `video_url` / `thumbnail_url` can be fetched with the `myq_community` camera clip URLs (the *Snapshot* image entity already shows the latest one per device).

## Notifications on new history events

Every newly observed access event fires a `myq_community_access` event on the HA event bus with `event`, `device_name`, `serial_number`, `timestamp`, `video_url`, `thumbnail_url`, `community_id`, `community_name`. Notify on **every** event and attach the camera media only when the event has it:

```yaml
automation:
  - alias: "Notify on new myQ access event"
    trigger:
      - platform: event
        event_type: myq_community_access
    condition:
      # only events from the last 5 minutes (after a restart the first poll
      # re-announces the current history window, so guard against replays)
      - condition: template
        value_template: "{{ as_timestamp(trigger.event.data.timestamp) > as_timestamp(now()) - 300 }}"
    action:
      - choose:
          # event has a camera clip: attach snapshot + video
          - conditions:
              - condition: template
                value_template: "{{ trigger.event.data.thumbnail_url not in ('', none) }}"
            sequence:
              - service: notify.mobile_app_your_phone   # your notify target
                data:
                  title: "{{ trigger.event.data.device_name }} — {{ trigger.event.data.event }}"
                  message: "{{ trigger.event.data.timestamp }}"
                  data:
                    image: "{{ trigger.event.data.thumbnail_url }}"
                    video: "{{ trigger.event.data.video_url }}"   # ~30 s mp4 clip, Android companion app
                    clickAction: "/lovelace/0"
        # no camera clip: plain text notification
        default:
          - service: notify.mobile_app_your_phone
            data:
              title: "{{ trigger.event.data.device_name }} — {{ trigger.event.data.event }}"
              message: "{{ trigger.event.data.timestamp }}"
```

`image` works on both iOS and Android companion apps; `video` (the ~30 s mp4 clip, ~8 MB) on Android. The URLs are absolute (myQ video host) and authorized by their `shareCode`, so the phone loads them directly — note the link is bearer-less, treat it as sensitive while valid.

### `myq_community.create_guest_pass`
Creates a guest/visitor pass (like the app's Guest Pass → Create). Fields: `community_id` (optional), `pass_name`, `pass_type` (`temp`/`delivery`/`recurring`/`visitor`, default `temp`), `guest_name`, optional `phone`, `entry_code`, `business_name`, `access_points` (list of device serial numbers the pass can open — see the guest-pass-devices/entrances list), and `recurrence` (dict, e.g. `{"recurrence_type": "once", "start_date": "2026-01-01", "start_time": "09:00:00", "end_date": "2026-01-02", "duration": "10.00:00:00", "weekly_days": []}`). Returns the created pass with its share `url` and `entry_code`.

```yaml
action: myq_community.create_guest_pass
response_variable: pass
action_response: pass
data:
  community_id: COMM-0001-0000-0000-000000000000
  pass_name: "Dentist appointment"
  pass_type: temp
  guest_name: "Dr Smith"
  phone: "+15551234567"
  access_points: ["ZCAP-0001-0001-0000-000000000001"]
```

### `myq_community.delete_guest_pass`
Deletes a pass by `pass_id` (get IDs from the guest passes sensor's `passes` attribute). Optional `community_id`.

```yaml
action: myq_community.delete_guest_pass
data:
  pass_id: "VPASS-0001-0000-0000-000000000001"
```

## Dashboard card

The community **activity sensor** carries the 20 most recent events in its `recent` attribute (each with `time`, `event`, `device`, `serial_number`, `video_url`, `thumbnail_url`), refreshed every poll. A ready-to-use card (raw card editor) — replace the sensor name with your community's activity sensor:

```yaml
type: markdown
title: Access history
content: |
  {% set evs = state_attr('sensor.my_community_activity', 'recent') %}
  {% if evs %}
  {% for e in evs %}
  - **{{ e.device or e.serial_number }}** — {{ e.event }} —
    {{ as_timestamp(e.time) | timestamp_custom('%b %d, %I:%M %p') }}
    {% if e.thumbnail_url %}
    ![snapshot]({{ e.thumbnail_url }})
    {% endif %}
    {% if e.video_url %}
    [▶ play ~30 s clip]({{ e.video_url }})
    {% endif %}
  {% endfor %}
  {% else %}
  No access events yet.
  {% endif %}
```

The `thumbnail_url` / `video_url` values are absolute URLs on myQ's video host (`web.tend-us.video.myq.com`) and carry a `shareCode`, so the dashboard browser loads them directly — no token needed. Each event clip is a **~30 second mp4** (~8 MB, `video/mp4`; the "gif" look in notifications is just the phone's inline preview of the clip). The built-in markdown card can't embed a `<video>` tag (it's sanitized), so the card links the clip — tapping it plays the mp4 in a browser tab. For inline playback inside a card you'd need a custom card (e.g. a video-capable card via HACS). For the *latest* snapshot per gate/door, a grid of picture cards works too:

```yaml
type: grid
columns: 2
cards:
  - type: picture-entity
    entity: image.front_door_snapshot
  - type: picture-entity
    entity: image.north_gate_snapshot
```

For the full history on demand, call `myq_community.get_history` (see above).

## Troubleshooting

- **Setup fails with "cannot connect"**: the myQ Community cloud may be down; retry in a minute.
- **"Invalid one-time code"**: codes expire quickly; request a new one and re-enter it.
- **Integration asks to re-authenticate**: log in once more; the new refresh token is saved automatically.
- Enable debug logs with:
  ```yaml
  logger:
    logs:
      custom_components.myq_community: debug
  ```

## Disclaimer

Unofficial and not affiliated with or endorsed by Chamberlain Group / myQ. Use only with your own account and devices. This integration is provided under the MIT license.


