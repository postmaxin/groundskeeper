# Yarbo MQTT protocol reference

What the robot exposes over MQTT, locally and through Yarbo's cloud, as observed from a Yarbo with the mower head
in autumn 2026. Write commands are in [`map-writes.md`](map-writes.md); state and error codes in
[`robot-states.md`](robot-states.md).

Tools in `tools/`: `yarbo_cloud.py` (a cloud diagnostic on Yarbo's SDK) and `yarbo_capture.py` (records the cloud
broker). Firmware V3.14.4x closes the local broker (see Access control).

## Brokers

| Thing | Value |
|---|---|
| Robot (rover) | `<robot-ip>`, EMQX on **1883 plain, anonymous** (closed from firmware V3.14.4x). Open TCP ports: 22, 1883, 8083 (EMQX WebSocket), 8084 (TLS), 8088, 8089, 8090, 8883 |
| Data Center (base station) | No open ports. The rover talks to it over HaLow. |
| Serial in topics | `{SN}`, the robot's serial, e.g. `YB0000DEMO0001` (uppercase works; lowercase is also granted) |

Find the robot on the network by its DHCP client name (it contains "yarbo"), not by a MAC vendor prefix.

**Cloud routing** (from the SDK source, `yarbo_robot_sdk/client.py` and `mqtt_client.py`): per serial, the SDK asks
a migration endpoint whether the robot has moved to the newer dedicated EMQX broker. New broker: `user=email,
pass=JWT`. Legacy broker: `user=JWT, pass=""`. Hosts come from the unauthenticated
`GET https://data-api.yarbo.ai/sdk/config`. A `Not authorized` from the new broker usually means a stale session
(the SDK can swallow a failed token refresh), not a problem with the account.

**How the official app picks a broker** **[static read]** (Yarbo app 3.19.10; see Access control for the label): it
asks its own migration query whether the robot is migrated (`data.migrated`). Migrated selects a **Tencent TDMQ**
broker with username = the JWT and an empty password; not migrated selects a **dedicated EMQX Cloud** broker with
username = the account email and password = the JWT. Both hosts are fixed in the app (port 8883), which never calls
`/sdk/config`. Its other modes are the Rover Hotspot (below) and a legacy one that 3.19.10 never selects.

The app's query is not the SDK's: it is a different path (an MQTT migration query, where the SDK asks an EMQX
migration query) on a different cloud host. The two agree on one broker: the SDK's built-in default for its new
broker is the same dedicated EMQX Cloud host the app uses when not migrated, with the same email + JWT credentials.
So "migrated" means different things to the two. The likelier reading is two separate migrations: from the legacy
broker to EMQX (the SDK's flag), then from EMQX to TDMQ (the app's flag). The other reading is that the app's flag
reverses the SDK's; the code alone does not settle it.

The panel follows the SDK, not the app (`app/cloud.py`): migrated → the SDK config's `new_mqtt_host` with the SDK's
new-broker credentials, otherwise its `mqtt_host` with the legacy ones; `cloud.status()["broker"]` says which
(`new` or `legacy`) and the host. Whether any robot is on the app's TDMQ broker yet has not been seen.

**Official command catalogue:** the SDK's `devices/yarbo_Y.json` → `control_topics`. It covers plan run control
(`start_plan`, `pause`, `resume`, `stop`, `cmd_recharge`), blade, lights, sound, child lock, follow mode, person
detection, obstacle handling, wireless charging and the read requests. **It has no map, plan or schedule writes and
no manual drive.** Those are learned by watching the official app on `snowbot/{SN}/app/#`.

**Run command payloads** (the SDK's `modules.py`): `start_plan {"id": <plan id>}`, and
`start_plan {"id": <plan id>, "percent": <whole number>}` to start part-way through the plan
(`start_plan(plan_id, start_percent)`; the SDK adds `percent` only when it is above 0). A capture of the official app
showed `percent` on its `start_plan` too, equal to the one in the `preview_plan_path` just before. The panel sends
`percent` 1 to 99 only (`control.START_PERCENT_MAX`). **Not yet shown on a robot from the panel:** how the robot
measures the percent (area or route length) and what it reports as plan progress after such a start.
`cmd_recharge {"cmd": 2}`; `pause`, `resume` and `stop` take `{}`.

## Message format

- **Requests:** `snowbot/{SN}/app/{cmd}`, payload `zlib.compress(json.dumps({...}))`. **[static read]** The app
  compresses only when the robot's firmware version, as the app reads it, is 3.9.0 or later (or not yet known),
  and sends plain JSON otherwise; it decides per incoming message whether a payload is compressed.
- **Replies:** `snowbot/{SN}/device/data_feedback`, zlib JSON `{topic: <cmd>, state: 0, msg, data}`. `state` 0 is
  success; negative values are errors with a message.
- **Replies are matched by topic name only.** There is no request id. Two requests for the same command in flight
  cannot be told apart, so a client must serialise them and check any id the reply carries. **[static read]** The
  app does the same: it takes the first `data_feedback` whose `topic` equals the command name. It waits 5 s by
  default and 15 s for most reads and writes; some wait longer (for example 60 s for `change_to_wifi` and
  `read_global_params`, 90 s for `preview_plan_path`). Run commands, the keep-awake and `clear_plan_state` are sent
  without waiting for one.
- **Subscriptions** **[static read]**: the app subscribes to one filter, `snowbot/{SN}/device/+`, not to `app/#`,
  and drops a message whose topic names another serial. The panel subscribes to `snowbot/{SN}/device/#` and
  `snowbot/{SN}/app/#`, the second to see the official app's commands (`app/cloud.py`).
- **Heartbeat:** `snowbot/{SN}/device/heart_beat`, **plain** JSON `{"working_state":0|1}`, about 0.6 Hz, always on.
- **`DeviceMSG`** streams at about 1–2 Hz only while the phone app is connected. Otherwise poll `get_device_msg`.
- **Run commands get no reply** on either broker. Confirm them by the robot's state changing.
- Other device streams seen: `device/recharge_feedback`, `device/cloud_points_feedback`, `device/combined_odom_path`
  (the trail while the app records a boundary by driving).
- **Firmware update reports** **[static read]** (3.19.10): `snowbot/{SN}/device/ota_feedback` carries
  `deployment_id`, `update_version`, `progress`, `start_time` and `state`; the app shows an update dialog or a
  progress dialog from it. What each `state` value means, the range and unit of `progress` and `start_time`, and how
  often the robot sends it are not known: no robot has been seen sending it yet. The panel keeps the latest version,
  progress (taken as 0–100) and state, never `deployment_id`, and holds starts while progress is strictly between 0
  and 100 (`app/recorder.py` `_on_ota`). It sends nothing about updates (`set_ota_config` stays unsent). A progress
  the panel can't read (not a number, or outside 0–100) starts no hold and ends none: only 100 from the held update,
  or 10 minutes without an in-progress report, ends one. The report is kept in memory only and forgotten when the
  robot changes, so a panel restart during an update loses the hold until the robot reports again.
- The official app no longer sends a `get_controller` handshake (recordings of 2026-10-21: lights, sound,
  undocking, manual driving and return to dock, none with a handshake). It sends `set_working_state` every few seconds
  while open, apparently a keep-awake. Read requests and plan/map saves never needed a handshake.

## Access control (after the September 2026 "cleaning up MQTT" firmware)

Firmware V3.14.4x closes the local broker: connections to 1883 are refused. The panel is cloud only since then (#91).
The local rows below are what earlier firmware showed.

| Operation | Result |
|---|---|
| CONNECT, no credentials | **accepted** |
| SUBSCRIBE `#`, `$SYS/#` | **refused** (128) |
| SUBSCRIBE `snowbot/{SN}/device/#`, `snowbot/{SN}/app/#`, `snowbot/{SN}/#` | **granted** |
| SUBSCRIBE `snowbot/+/device/heart_beat` (serial unknown) | **granted**; heartbeats arrive every few seconds with the serial in the topic (checked 2026-10-20). The panel's robot discovery relied on it before it went cloud only |
| PUBLISH read requests (`get_device_msg`, `get_map`, `read_gps_ref`, `read_all_plan`, …) | **answered** |
| Action commands, locally | **accepted** for `set_sound_param`: published on the local broker with no cloud and no handshake, it answered "Sound settings updated successfully." (state 0) on `device/data_feedback` and `StateMSG.enable_sound` followed, both ways. **Run commands too** (from the dock): `start_plan {"id": 2}`, `pause`, `stop` and `cmd_recharge {"cmd": 2}` on the local broker each showed in the robot's state within about 2 s (planning 2 and off the dock; `planning_paused` 1; planning 0 with "no plan working"; `on_going_recharging` 2, then docked and charging). Still no reply to run commands: confirm by state |
| `light_ctrl` from the official app | **ignored** on the dock and when off it (2026-10-21): `LedInfoMSG` never showed the sent values; the lights seen while driving are the robot's own (head 50, sides 150) |
| **Cloud broker** (account session): SUBSCRIBE `snowbot/{SN}/#`, `/app/#`, `/device/#` | **granted for the account's own robot**; `snowbot/#` and `#` refused. The phone app's commands are visible here. |

Re-check after any firmware update whether the local broker accepts a connection on 1883.

**The phone app talks to the robot through the cloud broker, even on the home Wi-Fi.**

Lines marked **[static read]** on this page come from the official Android app's code (version 3.19.10, compared with
3.19.7), read without running it: nothing was sent to a robot and none of it is a capture. They say what the app is
written to do, not what a robot was seen to do.

**The official app's other routes** **[static read]**, the same in 3.19.7 and 3.19.10: besides the cloud broker it has
a Rover Hotspot mode, in which the phone joins the robot's own Wi-Fi access point and speaks MQTT to a fixed address
on it, port 1883, and a Bluetooth (BLE GATT) link to the rover that carries the same command names. Neither is the
home-network broker that V3.14.4x closed, which the app never used. In 3.19.10 a publish goes over Bluetooth only when
a new link watchdog says the link can deliver it now, and through the cloud otherwise; 3.19.7 used Bluetooth whenever
the rover was connected over it. Neither route has been tried from the panel, which stays cloud only (ADR 0007);
Bluetooth is open to contributors under ADR 0011.

**Yarbo's own read-only set** **[static read]**, 3.19.10: for a session whose sign-in token carries the after-sale
role (which the app also gives to `view` sessions), the app refuses before sending any command whose topic is not one
of these 28. It is a gate in the app, not on the robot or broker. Other roles are not limited to this list, but two
of its commands are after-sale only: the app refuses `set_plan_roller`, and `mower_head_sensor_switch` with a state
of 0 or more, for any other role. The 28:
`get_device_msg`, `set_working_state`, `get_map`, `read_gps_ref`, `read_all_plan`, `read_schedules`,
`get_all_map_backup`, `get_plan_history`, `set_plan_roller`, `read_global_params`, `read_all_area_params`,
`read_area_params`, `read_blower_area_params`, `read_blower_pathway_params`, `read_deadend_params`,
`read_mower_area_params`, `get_clean_area_path`, `preview_plan_path`, `preview_snowbot_area_path`,
`check_map_connectivity`, `get_connected_wifi_info`, `get_connect_wifi_name`, `get_wifi_list`,
`get_saved_wifi_list`, `bag_record`, `get_plan_feedback`, `get_recharge_path`, `mower_head_sensor_switch`.
Not all of them are reads: `set_working_state`, `set_plan_roller`, `bag_record` and `mower_head_sensor_switch` are on
it. Seven of the panel's `READ_ONLY_COMMANDS` are not: `read_all_clean_area`, `read_low_cfd_config`,
`read_tow_params`, `get_map_buckup_from_id`, `read_mower_pathway_params`, `read_pathway_params` and
`read_sidewalk_params`.

## Read commands

| Command | Returns |
|---|---|
| `get_device_msg` | Everything: battery (capacity, health, six cell temperatures, voltage, current); RTK (lat/lon, status, satellites, heading and DOP, raw GNGGA for rover and base); `CombinedOdom` x/y/phi and confidence; IMU pitch/roll/yaw; wheel speeds, distances, currents; blade motor rpm/current/temperature per blade; rain sensor; HaLow link strength; RTCM stats per source; `StateMSG` (working_state, error_code, stuck, obstacle, pedestrian, schedule_id, on_going_*); firmware versions; camera states; CPU/memory |
| `get_map` | `data` = base64(zlib(JSON)) with `areas`, `nogozones`, `novisionzones`, `pathways`, `sidewalks`, `allchargingData`, `deadends`, `elec_fence`, plus per-area `snowPiles`/`leaf_piles`/`humps`/`trimming_edges`. Each feature has `range: [{x, y, phi}]` in **local metres** from its own `ref: {latitude, longitude}` (x west, y north) |
| `read_gps_ref` | The map origin (lat/lon/height, `rtkFixType`) |
| `read_all_plan` | `{"data": [{id, name, areaIds, enable_self_order}, ...]}` |
| `read_all_clean_area` | Every area's full record (what an in-place area save starts from) |
| `read_mower_area_params {id}` | One area's mow settings; id 0 in the answer = never saved (robot defaults) |
| `read_mower_pathway_params {id}` | One pathway's mow settings |
| `read_deadend_params {id}` | One dead end's settings; id 0 = never saved, which does not say which dead end it is |
| `read_area_params {id}` | A snow blower area's settings. **[static read]** (app 3.19.10): the app waits 15 s for the answer; its keys are in `map-writes.md` (Snow blower area settings). Answer captured in #131 (firmware 3.14.11): `data` is the record, with its `id`; id 0 = never saved |
| `read_pathway_params {id}` | A pathway's snow blower settings, the same record. **[static read]** (app 3.19.10), 15 s; in the same #131 capture as `read_area_params` |
| `read_sidewalk_params {id}` | A snow blower sidewalk's settings (the app also reads a patrol line's with it). **[static read]** (app 3.19.10), 15 s; no answer seen yet |
| `read_novisionzone {id}` | `{area_id: -1, by_pass_level, enable, id, name, range, ref}` |
| `read_low_cfd_config` | Per-area low-confidence (dead-reckoning) limits, each area's size in m², `enable_advanced_fusion` |
| `read_tow_params` | `{enable, move_speed}` |
| `read_global_params {id}` | Global settings (read by the app on opening) |
| `read_schedules` | `{"data": [record, ...]}`; `[]` when the robot has no schedules |
| `read_no_charge_period` | `[]` when none |
| `read_recharge_point` | The active charging point: `chargingPoint`/`startPoint` `{x, y, phi}`, `straightPhi`, flags |
| `get_plan_feedback` | The running plan's progress, or "no plan working" |
| `get_all_map_backup` | `data` is a JSON string: a list of `{id, name, timestamp (s), is_auto_backup}` |
| `get_map_buckup_from_id {id}` | One backup's map (**sic, the robot's spelling**) |
| `get_wifi_list` | `{"wifi_list": [...]}`: about 20 networks, strongest first |
| `get_connect_wifi_name` | The connected network, `{ip, name, signal}` [static read]; no answer when there is none |
| `read_clean_area` | `state: -2` "An error occurred while reading the area data"; use `read_all_clean_area` |

Compute-only requests (the robot calculates and answers; nothing on it changes):

| Command | Returns |
|---|---|
| `preview_snowbot_area_path {range, id, ref, algorithm_type, push_snow_dir, snowPiles, leaf_piles, slope_degrees}` | `{path: [{x, y, phi}], total_time (s)}` in the area's `ref` frame, using the area's saved settings. Works locally; takes about ten seconds and a thousand-odd points for a large area |
| `preview_plan_path {id, percent}` | The app sends it right before `start_plan`. Not yet known whether it only computes |
| `check_map_connectivity {ids}` | In Yarbo's own read-only set **[static read]** (app 3.19.10, above); community projects describe it as a check after a map write. Not used by the panel yet (#229) |

**Privacy:** `get_map`, `read_gps_ref` and `get_device_msg` contain the home's GPS position, and the device
snapshot also carries the LTE SIM ICCID. `get_wifi_list` names nearby networks. Keep raw dumps out of anything
committed or synced.

### Map backups

- `get_all_map_backup {}` lists up to 20 backups (10 manual + 10 automatic slots). Names seen: "Auto Saved",
  "Manually Saved N", or user names.
- `get_map_buckup_from_id {"id": N}` answers in about 0.25 s on reply topic `get_map_buckup_from_id`
  (`get_map_backup_from_id` is reported to be an alias). `data` is a **plain dict** (not base64): the same map as
  `get_map` but with **singular keys**: `area`, `nogozone`, `novisionzone`, `pathway`, `sidewalk`, `deadend`,
  `elec_fence`, `chargingPoint`, `chargingPoints`, plus `id`, `name`, `timestamp`, `is_auto_backup`, `ref`, `dc`.
- **Backups hold a second copy of every pathway and sidewalk** (same name and points, fresh ids, other start/end
  ids). De-duplicate before comparing a backup with the live map.
- **Feature ids are global across kinds and look sequential, and the robot reuses freed ids.**

### Wi-Fi list

`signal` is a **string, 0–100** (a quality percentage, not dBm); `security` like `WPA2`, `WPA3`, `WPA2/WPA3`;
`saved` true for networks the robot has joined before. Each request is a fresh scan of about 4 s. While mowing on a
weak link the answer can take 30–60 s, and a request sent after a timeout can be answered together with the old one
(two answers about 0.1 s apart), so a client should use long timeouts, drop repeats and not place late answers on a
map.

The `get_connect_wifi_name` answer has not been captured. **[static read]** (3.19.10): the app reads it as
`{"ip": "<robot's LAN address>", "name": "<SSID>", "signal": "<signal>"}`, with `signal` `"-1"` when it is missing;
the unit of `signal` is not known (the scan's is 0–100). The panel takes the name from `name` (or `wifi_name`,
`ssid`, or a plain string), shows the signal from the latest scan only, does not show the address, and reads no
answer as "no network".

### Wi-Fi writes

Both seen from the phone app on the robot's `app/` topics (`forget_wifi` 2026-10-05, `change_to_wifi` 2026-10-10,
the latter mid-plan); their `data_feedback` replies were not recorded.

| Command | Payload | Notes |
|---|---|---|
| `change_to_wifi` | `{"wifi_name": "<SSID>", "password": "<password>"}` | Join a network. The robot kept mowing when the app sent it mid-plan |
| `forget_wifi` | `{"wifi_name": "<SSID>"}` | Forget a saved network |

**[static read]** (3.19.10): the app adds `password` to `change_to_wifi` only when it has one. To rejoin a saved
network it sends `{"wifi_name": "<SSID>"}` alone. It waits up to 60 s for the reply to `change_to_wifi` and 30 s for
`forget_wifi`.

Because the replies are unknown, the panel (`app/network.py`) confirms a join by `get_connect_wifi_name` naming the
network and a forget by a fresh `get_wifi_list` no longer marking it `saved`. It sends both as captured writes
(through the map writer and the cloud route), only while the robot is docked with no plan. The password is a secret:
`codec.redact` masks it in stored captures and events, and the control log stores neither it nor the network's name.

**Capture needed:** what the robot does with the app's rejoin of a *saved* network without a password (above; an
empty password could replace the working one), what the app sends to join an *open* one, and what `security` an open
network reports. Until then the panel always sends a password and does not join open networks.

### Link strengths in the device message

`halow_status.strength` is the HaLow link in dBm (the robot falls back to 4G at −82 dBm and returns at −77,
`robot-states.md`). `net_module_status` carries `lte_status`, `lte_signal`, `lte_rssi`, `lte_rsrp`, `lte_rsrq`,
`lte_csq` and `lte_netera`: all 0 on a robot that was on HaLow and Wi-Fi; their units are not confirmed, so the panel
shows them as reported. Wi-Fi strength is not in the device message; only a scan gives it.

### The robot's own CPU, memory and disk (`system_info`)

The device message carries a `system_info` block with the robot computer's own readings. Its keys are **flat dotted
strings** (`"cpu.Usage"` is one key, not `cpu` then `Usage`); the panel reads either form. Every key may be missing.

| Key | Value | Unit |
|---|---|---|
| `cpu.Temperature` | string such as `"40.5 °C"` | °C (the panel reads the number) |
| `cpu.Usage` | number | percent of the whole CPU, 0 to 100, as reported (not clamped) |
| `mem.MemAvailable`, `mem.MemFree`, `mem.Cached` | integer | kB, as in `/proc/meminfo` |
| `userdata.disk.availableSize`, `userdata.disk.usedSize` | integer | bytes, the robot's user-data partition |
| `topProc` | list of `{command, cpuUsage, pid}` | `cpuUsage` is per process and can pass 100 |

`topProc` exists but the panel does not read it: process names and PIDs are not needed and the list has no fixed
size. The metrics endpoint turns these into `yarbo_cpu_usage_ratio`, `yarbo_memory_*_bytes` (kB times 1024) and
`yarbo_disk_*_bytes`. The units come from one robot's messages.

## Commands the phone app sends that are not writes

| Command | Payload | Notes |
|---|---|---|
| `set_working_state` | `{"state":1}` | Keep-awake while the app is open; see below the table |
| `cmd_vel` | `{"vel":0.0,"rev":0.0}` | **Manual drive** (linear/angular velocity). The app zeroes it on opening and streams it from its joystick. Not in the SDK. **Never send it.** |
| `cmd_roller` | `{"vel": 1000}` | A motor command sent in bursts around blade switches and on opening. Never send it |
| `smart_vision_control` | `{"state":0}` / `{"state":1}` | Live view off/on; see [Robot video](#robot-video-agora) |
| `mower_head_sensor_switch` | `{"cmd": 0}` or `{"state": -99}` | A status query on opening; reply state 33, "status query feedback" |
| `wireless_charging_cmd` | `{"cmd": 0}` | Sent by the app on opening and closing. **[static read]**: 0 ends charging (the app's "docking station off"), 1 turns the docking station on, 2 is sent after a 0 when the app's no-charging-period alert fires (one reading: when the user picks Start Charging in the dialog shown at `charging_status` 4, `robot-states.md`) |
| `cmd_recharge` | `{"cmd": 2}` | Return to dock |
| `cmd_motor_protect` | `{"state": 15}` | Seen once after a boundary recording |
| `correct_map` | `{}` | The app's map-drift correction. Refused with state −5 "yarbo rtk status is not 4" without a fixed RTK; never sent by the panel |

Restart and shut down, from the app's shutdown screen; the panel sends neither:

| Command | Payload | Notes |
|---|---|---|
| `restart_container` | `{}` | Restart the robot's system. Seen from the app; **[static read]** it waits 15 s for a reply |
| `shutdown` | `{}` | **[static read]**: shut the robot down; waits 15 s for a reply |

`set_working_state {"state":1}` [observed]: the app sends it about every 4 s while it is open. The robot streams its
cameras only while someone sends it: with `smart_vision_control` on and no keep-awake it publishes nothing. The app
switches the cameras off when it goes to the background. The panel sends it only for the Cameras tile, state 1 only,
through the controller like any command, at most 15 min per press of play (design.md §13).

What the app's code adds **[static read]**:

- **Keep-awake.** In 3.19.10 a timer sends `set_working_state {"state":1}` every 4 s for as long as the app's MQTT
  session is connected or the phone is linked over Bluetooth, on every screen, and the app sends one more on each
  `heart_beat` with `working_state` 0. It goes through the cloud when connected, else over Bluetooth, else not at
  all. It is the app's only wake command. 3.19.7 had no fixed timer: it sent the wake, throttled, on robot messages
  and on heartbeats.
- **The app's assistant ("Yarbie")**, new in 3.19.10, can send `cmd_vel` (spoken "move forward", "turn", "back up",
  repeated every 200 ms), `start_plan` with a start percent, `stop`, `cmd_recharge`, `light_ctrl`, `cmd_buzzer`,
  `set_sound_param`, `mower_speed_cmd {"state": n}`, a blade-height command, `correct_map` and `set_working_state`.
  So a `cmd_vel` or `start_plan` seen on the robot's `app/` topics need not come from a person's joystick or plan
  screen. Whether the assistant is switched on for every user is not known. The panel still never sends `cmd_vel`
  (ADR 0002).
- **Calibration status.** 3.19.10 listens on `snowbot/{SN}/device/odc_calib_state` for `{state, code}`, where `state`
  can be `"rejected"` and `code` can be `"BUSY"`. What it calibrates is not confirmed, and no robot has been seen
  sending it. While the Bluetooth link is up, it is one of three device topics the app still takes from the cloud
  (with `data_feedback` and `ota_feedback`).
- 3.19.10 adds and removes no `app/` command names, and its telemetry protobuf schema is the same as 3.19.7's.

## Bluetooth (BLE) link (not used by the panel)

The panel is cloud only (ADR 0007) and sends nothing over Bluetooth. This section records how the official app's
Bluetooth link to the robot works, so a future route (draft ADR 0017, fork only) starts from known framing. It comes
from a static read of the Android app, not from a capture: nothing was sent to a robot. Every number marked **to
confirm** is a literal the decompiler may have shown doubled (Dart tags small integers), and waits for an HCI capture.

The link is not a separate command set. It carries the same topics and payloads as the cloud path, so `cmd_vel` and
the motor commands in the table above travel over it too (ADR 0002: never sent).

### Discovery and GATT
- Advertised name: `Yarbo Rover <last 7 characters of the serial>` or `Yarbo Mini <last 7 characters>`, for example
  `Yarbo Rover EMO0001` for the demo serial `YB0000DEMO0001`. The model code inside the serial that
  picks Rover or Mini, and which code is which, are **to confirm by capture**.
- One service per model, scanned for by UUID: `00000000-0000-0000-00aa-bbccdd010101` (2024 robot) and
  `00000000-0000-0000-00aa-bbccdd010110` (2026 Mini).
- One characteristic, `00000000-0000-0000-000f-00dc0de00001`, for both directions: the app writes chunks to it
  (write without response) and subscribes to notifications on it. Its exact GATT properties are **to confirm by
  capture**.
- Data Center (RTK base) and docking-station devices use other services and text protocols; they do not carry robot
  commands and are not described here.
- Requested MTU 500 and connect-time MTU 512: **to confirm by capture**. The link counts as up on the first
  notification, and the app drops it after about 20 s with no data (the exact period is **to confirm**).
- Range: the app's own text says within about 5 m without obstacles (3 m for the Mini's Bluetooth mapping).
- Pairing, bonding and any application-layer authentication: none seen in the app. Whether the robot enforces any is
  unknown and **to confirm by capture**.

### Packet
Each chunk is one protobuf `Packet`, written as one GATT write. There is no extra header, length prefix or checksum.

| Field | Name | Type | Notes |
|---|---|---|---|
| 1 | `totalPackets` | `google.protobuf.UInt32Value` | Number of chunks in the message |
| 2 | `packetIndex` | `google.protobuf.UInt32Value` | Position of the chunk, 1-based (**to confirm**) |
| 3 | `topic` | `google.protobuf.StringValue` | The last `/` segment of the cloud topic, such as `get_device_msg` |
| 4 | `timestamp` | `google.protobuf.UInt64Value` | Milliseconds since the epoch |
| 5 | `data` | `bytes` | One slice of the message body |

The numeric fields are the protobuf wrapper types, so each is a nested message with its value in field 1.

### Body, compression and chunking
- The body is the JSON of the payload as UTF-8 (`{}` when there is none). Five map topics use protobuf instead of
  the cloud's JSON: `save_clean_area`, `preview_snowbot_area_path`, `save_pathway`, `save_deadend`, `save_sidewalk`.
  Whether the robot also accepts JSON for them is **to confirm**.
- On a Bluetooth module at version 1.1.43 or later (the version `ble_version` reports; the threshold and the key are
  **to confirm**) the body is zlib-compressed, as the cloud path does. Older modules take it uncompressed.
- Chunk size is `mtu - 120` when the MTU is over 100, else the MTU itself (**to confirm**: the MTU, and the 120).
  A message that fits is one chunk with `totalPackets` 1.
- The receiver collects chunks by `packetIndex` until `totalPackets` have arrived, joins them in index order, then
  decompresses if the data is zlib and decodes it by topic.

### Replies and telemetry
The robot streams `data_feedback`, `heart_beat` and the other feedback topics, and answers requests, over the same
characteristic in the same `Packet` framing. After decoding they have the same types as the cloud path's, so the
parsers described above apply. While the link is up the app takes the cloud's `data_feedback`, `ota_feedback` and
`odc_calib_state` only, and ignores other cloud topics.

### Topics only used over Bluetooth
When the link is up and the cloud is not, the app switches Wi-Fi provisioning to `ble_`-prefixed topics:
`ble_get_wifi_list`, `ble_get_connect_wifi_name`, `ble_get_saved_wifi_list`, `ble_change_to_wifi`, `ble_forget_wifi`,
`ble_pair_halow` and `ble_set_dc_info`. Their payloads are **to confirm by capture**. `get_sn` over Bluetooth is how
the app reads the serial when it adds a robot.

## Robot video (Agora)

The robot's cameras are not served on the LAN. The robot publishes each camera to Agora's real-time network, and the
phone app joins as a viewer with a token it asks Yarbo's cloud for. The panel uses this route (`design.md` §13)
for the Cameras tile. Evidence is a recorder that has run daily against one robot and a live check of the
token request, not a stored capture of the app, so each line is marked **[observed]** (seen working in that recorder or
check, with no capture to link) or **[unconfirmed]**. Nothing here is **[captured]**. A static read can show what the
app sends (ADR 0014), but what the robot does in reply needs evidence from traffic, so a capture is still wanted for
the observed lines.
No value here is real; serials, tokens, keys and salts are synthetic or shortened.
Lines marked **[static read]** say what the official app's code does (see Access control), not what was seen.

**Switching the view on.** The app publishes `smart_vision_control {"state":1}` on
`snowbot/{SN}/app/smart_vision_control` over the cloud broker (see the table above). The reply is "Smart vision
control command sent: N". No stream URL, SDP or token goes over MQTT. **[observed]** that the robot publishes
video after `{"state":1}`.
`{"state":0}` is the app's "off". **[observed]**: `{"state":0}` sent from another cloud session switched off the
official app's live view on the owner's phone, so it cuts the view for anyone else watching. **[unconfirmed,
untested]**: whether it changes anything during a run besides the live view (obstacle detection in particular).
That is why a client sends only `{"state":1}`: the panel's controller refuses any other state (`control.check`,
"Cameras on only") and leaves switching off to the robot or the app. `{"state":1}` is allowed idle or during a run,
with the same robot-online and route checks as pause, stop and dock. Only a person at the panel can send it (not
tokens, the MCP server, the scheduler or the guards), and only through the cloud broker, the panel's only route
(`ON_ONLY` in `app/link.py`).

**[static read]** The app sends `{"state":1}` when its camera screen opens and when it comes back from the
background, without waiting for the reply, and `{"state":0}` when the screen closes and when the app goes to the
background.

**Token request.** An authenticated POST to the cloud's *robot service*, a different host from the `data-api.yarbo.ai`
used for sign-in and broker discovery: an AWS API Gateway stage,
`https://4zx17x5q7l.execute-api.us-east-1.amazonaws.com/Stage` (`video.DEFAULT_SERVICE_URL`). The address is a fixed
string in the official Android app's package **[observed]**; without a sign-in the route answers code `A0230`
**[observed]**. The sign-in JWT, as `Authorization: Bearer <jwt>`, is accepted by it **[observed]**. Whether other
regions or accounts use another address is **[unconfirmed]**.

```
POST <robot-service>/yarbo/robot-service/robot/commonUser/getAgoraToken
Authorization: Bearer <jwt>

{"channel_name": "YB0000DEMO0001_middle_image", "sn": "YB0000DEMO0001", "uid": 888882}
```

```
{"code": "00000",
 "data": {"token": "007eJxSYmBg...", "key": "<hex>", "salt": "<base64>"},
 "message": "...", "sign": "..."}
```

- `code` `"00000"` is success. Any other code is an error with a `message`. **[observed]**
- `data.token` is an Agora AccessToken2 (`007` + base64 of zlib-compressed bytes). `data.key` and `data.salt` are the
  stream's encryption material. Together they give a live, decryptable view, so treat all three as secrets.
- **The App ID is not a response field.** It is the 32 hex characters embedded in the token (decompress the base64
  after `007` and match `[0-9a-f]{32}`). **[observed]** It belongs to Yarbo's Agora project. Never commit one.
- The token is minted for the `uid` in the request, so the viewer must join with exactly that `uid`.
- **Lifetime is not known** **[unconfirmed]**: the recorder fetches once per session and has not seen one expire.
- **Auth failures** **[observed]**: HTTP 401, and HTTP 200 with a body `code` of `A0230` (seen when every session was
  invalidated at once). A client should refresh its sign-in once and retry once.
- **What the official app sends** **[static read]**, the same in 3.19.7 and 3.19.10: one request with
  `"channel_name": "<SN>_*"` (a wildcard), `uid` as a decimal string and `"update_key": false`, then it joins all
  four camera channels with that one token. Whether the cloud grants a wildcard token to another client is
  **[unconfirmed]**; the recorder's one token per channel is what has been seen working.
- **Retries** **[static read]**: 3.19.10 makes up to 3 attempts, 400 ms apart, then tells the user they have no
  access to Smart Vision. 3.19.7 made one.

**Channels and uid.**

- One channel per camera: `<SN>_<cam>_image`, with `<cam>` one of `middle`, `left`, `right`, `back`. **[observed]**
  by the recorder, which asks for four tokens, one per channel. An older note that the channel is just the serial
  (one token) is **[unconfirmed]** and treated as stale.
- `uid` must be non-zero. **The robot publishes as uid 1**, so a viewer must use another non-zero uid.
  **[observed]** The recorder uses a fixed base plus a camera index.
- The app picks a random uid below 9,999,999 when the screen opens, and a new one, with a new token, when it comes
  back from the background. **[static read]**
- Which camera is which on the robot depends on the head fitted: `middle` is the front camera and what it sees
  changes with the head module. **[unconfirmed]** beyond the recorder's mower and leaf-blower use.

**Joining and decrypting.** **[observed]** with the native Agora SDK; **[unconfirmed]** with the browser SDK.

- The stream is encrypted. The recorder uses AES-128-GCM2 (Agora mode 7), with `key` as received and `salt`
  **base64-decoded to bytes** (the response carries it as base64 text).
- The app's code does the same **[static read]**: mode 7, `key` as received (not hex-decoded), `salt`
  base64-decoded to 32 bytes. With either one empty, it joins without turning encryption on.
- **A viewer must join as a broadcaster (host) to get video; it need not publish anything.** **[observed]** with
  the browser SDK: joined as audience, the tile saw the robot in the channel but no video, as an audience member is
  invisible to the other users; joined as host with nothing published, video arrived within seconds with the app
  closed. The official app joins as a broadcaster too (it has a talk-back microphone), and so does the recorder.
- **The robot stops publishing when the last broadcaster leaves.** **[observed]** After the only viewer left one
  camera's channel, it sent no video on the next camera's channel until `{"state":1}` was sent again, and a
  `{"state":1}` sent straight after the leave was lost (the robot stops a moment later); about 3 s after the leave it
  worked. A viewer that changes camera or rejoins for a new token waits that long, then sends it again.
- Frames arrive as H.264. The recorder also maps a codec id for HEVC, which has **[unconfirmed]** never been seen.
- With no publisher (robot asleep or the view not switched on) the join still succeeds and no video arrives. The
  recorder allows a couple of seconds after `{"state":1}` before expecting frames.
- The browser Web SDK needs the salt as a `Uint8Array`. **[unconfirmed]**
- Agora bills received minutes per stream to the owner of the App ID (Yarbo), not to the household. A client should
  watch one camera at a time and leave the channel when nobody is looking. There is no LAN route: a viewer on the home
  network still pulls the video from Agora.

## Low-confidence config

`read_low_cfd_config` returns `area_max_low_cfd_dis` (50 m: how far the robot may dead-reckon inside an area),
`path_max_low_cfd_dis` (10 m on boundaries and pathways), `draw_path_max_low_cfd_dis` (5 m while recording),
`enable_advanced_fusion`, `use_global_low_cfd_dis`, and each area's size in m². The size the robot reports for an
area can be the drawn polygon shrunk by about 0.3 m all round.

**[static read]** (Yarbo app 3.19.7): the app's matching write is `save_low_cfd_config`, a whole-config save; its
payload and the per-area `save_area_params` are in `map-writes.md` (Dead-reckoning limits). It waits 15 s for the reply.

## Validation facts

- An area recorded by driving can have 252 points (the largest seen), small self-crossing kinks (~0.3 m) and repeated
  points a few millimetres apart; the robot tolerates all of these.
- `slope_degrees` and `push_snow_dir` of 9999 mean "not set". Some `slope_degrees` hold uninitialised doubles (e.g.
  2.7e-312): send them back as read.

## RTK at the dock

A docked, idle robot often shows GGA quality 1 (no RTK fix), `rtcm_age = -1` and every RTCM counter at zero. In recorded runs
the fix and corrections arrive once it leaves the dock, so RTK is not a useful start gate (see `design.md` §10.3).
