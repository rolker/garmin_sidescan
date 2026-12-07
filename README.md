# garmin_sidescan

ROS 2 driver for the Garmin GCV-10 and GCV-20 sidescan sonar modules. It
decodes the sonar's imagery into `marine_acoustic_msgs/RawSonarImage`, and it
can turn transmit on and off and set the range.

A few Garmin terms used below:

- **GCV**: Garmin's black-box sonar module. The transducer plugs into it, and
  it connects to the rest of the boat over the Marine Network.
- **Marine Network**: Garmin's wired Ethernet network between chartplotters
  and sensors. It is a flat `172.16.0.0/16` network; devices pick their own
  addresses.
- **SideVü** is Garmin's name for the side-looking beams (port and starboard),
  **ClearVü** for the down-looking beam. The driver publishes each of the
  three as its own topic.

The driver works alongside a Garmin chartplotter; it does not replace it. The
chartplotter is needed to power up and wake the sonar, and its own controls
stay live. The driver does not undo a change made at the chartplotter. The
driver has no command to turn on the GCV-20's side-scan beams
([#2](https://github.com/rolker/garmin_sidescan/issues/2)), and its controls
have not been checked against everything the chartplotter can set.

ROS 2 Jazzy, `ament_python`, branch `jazzy`. Open work is tracked in the
[issues](https://github.com/rolker/garmin_sidescan/issues).

## Supported hardware

| Unit | Status | Notes |
|------|--------|-------|
| **GCV-20** with a **GT34UHD-TM** transducer | used for survey in 2026 | 16-bit samples. The beamwidths the driver publishes are the GT34UHD-TM's; with another transducer, check them |
| **GCV-10** | decoded from survey and bench recordings | 8-bit side-scan samples, 16-bit down-look. Needs its channel map and address set by hand (see [Parameters](#parameters)); no beamwidths published |

The driver tells the two apart from the imagery itself (`device: auto`).

## Before you start: hardware

### The chartplotter

The GCV only runs while a Garmin chartplotter on the same Marine Network is
powered. The chartplotter holds the GCV awake through dedicated pairs in the
Marine Network cable, and every GCV port goes dead when it is unplugged. Keep
the chartplotter on whenever you want sidescan.

We have only used the driver with one chartplotter, a GPSMAP 742xs. At the
chartplotter we turned on the side-scan and down-look channels once, and that
setting survived power cycles, so the chartplotter needs no attention when the
system powers up. We didn't write down the exact steps.

If auto-range is on at the chartplotter, the sonar changes its range on its
own. The imagery scale follows it, but the driver's `range_m` does not
([#3](https://github.com/rolker/garmin_sidescan/issues/3)).

Power up the chartplotter and the sonar before starting the driver. At
startup the driver sends transmit off; if it can't reach the sonar it reports
transmit as on, to be safe (see [Transmit safety](#transmit-safety)).

### Connecting the computer

We recommend putting a Garmin **Marine Network PoE isolation coupler
(010-10580-10)** between the Marine Network and the computer, following
Garmin's documentation (see [`docs/driver_notes.md`](docs/driver_notes.md#marine-network-cabling)).
We only learned of the coupler after a season of running the driver without
one, so the driver has not yet been tested with a coupler in place, and we
don't know whether running without it harmed our own equipment. We have also
seen a computer's gigabit port fail to work plugged into a GCV where another
computer's port worked; we suspect gigabit Ethernet using the pairs that keep
the GCV awake, but have not confirmed it.

Give the computer's port a static address in `172.16.0.0/16` that no Garmin
device is using. We set ours by hand; the GCV and chartplotter pick their own
addresses, so check what is on the network first.

The GCV has a built-in switch, and a computer plugged into it loses its link
whenever the GCV is powered down.

Set `iface_ip` to that address whenever the computer has more than one
network (a laptop on wifi counts), so the driver listens on the right port.

The GCV picks its own address (the last two numbers come from its hardware
address), so yours may not match the driver's default `gcv_ip`
(`172.16.3.0`). To find it, watch the imagery port once the sonar is pinging,
and read the source address:

```bash
sudo tcpdump -n -i <interface> -c 50 udp port 50220
```

Nearly all of these packets come from the GCV. The chartplotter also sends a
keepalive to this port once a second; that is the chartplotter's address, not
the sonar's.

The driver ignores imagery from any other address, so a wrong `gcv_ip` shows
up as no imagery at all.

The computer's firewall must let these through:

| Direction | Protocol | Address and port | What |
|-----------|----------|------------------|------|
| in | UDP multicast | `239.254.2.1:50220` | imagery |
| out | TCP | `<gcv_ip>:50227` | transmit and range commands |
| in | UDP multicast | `239.254.2.2:50050`, `239.254.2.11:51000` | status and chartplotter config, only recorded with `debug_raw` |

### Mounting

Mount the transducer as Garmin's instructions specify, and record where it is
mounted on the vehicle: the sensor frames in the TF tree are built from that
position (see [Sensor frames](#sensor-frames-tf)). We suggest measuring to
the bottom centre of the transducer.

## Install

Needs ROS 2 Jazzy (Ubuntu 24.04). One source dependency,
[`marine_control`](https://github.com/rolker/marine_control), is not a binary
package; [`garmin_sidescan.repos`](garmin_sidescan.repos) fetches it.

On a machine new to ROS development, first install the tools (`colcon`,
`rosdep`, `vcstool`) and set up rosdep once:

```bash
sudo apt install ros-dev-tools
sudo rosdep init        # once per machine; skip if already done
rosdep update
```

Then, in a shell with Jazzy sourced:

```bash
source /opt/ros/jazzy/setup.bash
mkdir -p ~/garmin_ws/src && cd ~/garmin_ws
git clone -b jazzy https://github.com/rolker/garmin_sidescan.git src/garmin_sidescan
vcs import src < src/garmin_sidescan/garmin_sidescan.repos
rosdep install --from-paths src --ignore-src -y
colcon build --packages-up-to garmin_sidescan
source install/setup.bash
```

## Quick start

```bash
ros2 launch garmin_sidescan example.launch.py \
    gcv_ip:=<GCV address> iface_ip:=<computer's Marine Network address>
```

[`launch/example.launch.py`](launch/example.launch.py) runs the driver,
`robot_state_publisher` on [`urdf/example.urdf.xacro`](urdf/example.urdf.xacro)
(a bare `base_link` with the sensor 0.5 m forward and 0.3 m down), and a
static `earth` → `base_link` transform standing in for navigation. Its
`prefix` and `name` arguments (default empty and `garmin_sidescan`) set the
frame prefix and sensor name together, e.g. `prefix:=boat1/`.

Transmit stays **off** until you turn it on. With the transducer in the water:

```bash
ros2 service call /garmin_sidescan/set_transmit \
    std_srvs/srv/SetBool "{data: true}"
ros2 param set /garmin_sidescan range_m 12.0
```

### Is it working?

The status line updates every 2 s:

```bash
ros2 topic echo /garmin_sidescan/status
```

```
tx=ON sound_speed=1500.0 pings(port/stbd/down)=812/812/812
```

The three ping counts should keep climbing while transmitting. Check the image
rate with `ros2 topic hz /garmin_sidescan/sonar_image_port`. On
`/diagnostics`, `garmin_sidescan: imagery` reads `receiving (last ping …s
ago)`, and `garmin_sidescan: transmit` reads `transmitting` or `standby`.
The imagery topics are best-effort, so `ros2 topic echo` on them needs
`--qos-reliability best_effort`. For a picture, see
[Viewing the imagery](#viewing-the-imagery). If something is wrong, see
[Troubleshooting](#troubleshooting).

[`launch/garmin_sidescan.launch.py`](launch/garmin_sidescan.launch.py) is the
driver alone, without frames, for a vehicle that brings its own description;
override `gcv_ip`, `iface_ip` and `frame_id`. A vehicle normally wraps one of
these launches in its own to set the namespace and frame prefix;
[`unh_echoboats_project11`](https://github.com/rolker/unh_echoboats_project11)
is a worked example on a survey boat.

## Recording

Record the imagery, the bottom range, the frames and the driver's state:

```bash
ros2 bag record \
    /garmin_sidescan/sonar_image_port /garmin_sidescan/sonar_image_starboard \
    /garmin_sidescan/sonar_image_down /garmin_sidescan/nadir_depth \
    /garmin_sidescan/water_temperature /garmin_sidescan/transmitting \
    /garmin_sidescan/status /garmin_sidescan/control/state \
    /diagnostics /tf /tf_static
```

Add your navigation topics; anything that places the imagery on the earth
needs the vehicle's pose (see [Navigation](#navigation)).

Leave `control/change` out of the main bag: replaying it while a driver is
running would send the recorded commands to the sonar again.

With `debug_raw:=true` the driver also publishes every packet it receives on
`debug/raw`, `debug/raw_status` and `debug/raw_config`. Recording those lets
you decode the data again later with a newer driver (see
[`tools/`](tools/README.md)). It is every imagery packet, around 540 a second,
so record them when you want that option and leave them out otherwise.

## Viewing the imagery

- [`tools/sidescan_waterfall.py`](tools/README.md) renders a waterfall image
  from a bag, offline.
- `rqt_sonar_waterfall` in
  [`rqt_operator_tools`](https://github.com/rolker/rqt_operator_tools) shows a
  live waterfall. It needs more source repositories;
  `garmin_sidescan.repos` lists them commented out.

There is no sidescan view in rviz yet.

## Troubleshooting

| Symptom | Things to check |
|---------|-----------------|
| ERROR `startup: could not assert transmit OFF (GCV unreachable?)` | The driver can't reach the sonar's command port. Is the chartplotter on? Is `gcv_ip` right, and can the computer reach it (cable, address, firewall)? The driver reports transmit as on until a transmit off goes through; once the sonar is reachable, call `set_transmit` with `false` |
| Transmitting, but the ping counts stay at 0 | Is `gcv_ip` the sonar's real address (the driver drops imagery from any other source)? Is `iface_ip` set on a computer with more than one network? Does the firewall let in the multicast? Check with `tcpdump` as in [Connecting the computer](#connecting-the-computer) |
| GCV-20: down-look pings climb, port and starboard stay at 0 | The side-scan beams are not on; the driver has no command for them ([#2](https://github.com/rolker/garmin_sidescan/issues/2)) |
| GCV-10: imagery on the wrong topics, or missing | Set `port_channels`, `stbd_channels` and `down_channels` for the GCV-10 (see [Parameters](#parameters)) |
| The swath changes on its own, or doesn't match `range_m` | Auto-range is on at the chartplotter ([#3](https://github.com/rolker/garmin_sidescan/issues/3)) |
| WARN on `garmin_sidescan: transmit`: `commanded … but device reports …` | Transmit was changed at the chartplotter, or a command didn't take |
| No link, or no traffic, with the computer plugged into the Marine Network | See the gigabit note in [Connecting the computer](#connecting-the-computer) |
| `ros2 topic echo` shows nothing on an imagery topic | Add `--qos-reliability best_effort` |

## Reference

### Topics

All names are relative to the node, so with the default node name and no
namespace they resolve to `/garmin_sidescan/<topic>`; `/diagnostics` is
absolute.

Published:

| Topic | Type | Notes |
|-------|------|-------|
| `sonar_image_port` | `marine_acoustic_msgs/RawSonarImage` | side-scan port; see [Message contents](#message-contents) |
| `sonar_image_starboard` | `marine_acoustic_msgs/RawSonarImage` | side-scan starboard |
| `sonar_image_down` | `marine_acoustic_msgs/RawSonarImage` | down-look (water column) |
| `nadir_depth` | `sensor_msgs/Range` | bottom range below the transducer, per ping, as the sonar reports it (checked against a multibeam to about 1 %). Not corrected for draft, tide or offsets |
| `water_temperature` | `sensor_msgs/Temperature` | water temperature at the transducer, about every 1.5 s (checked against a CTD cast) |
| `transmitting` | `std_msgs/Bool` | transmit state, latched |
| `status` | `std_msgs/String` | one-line status, latched, every 2 s |
| `control/state` | `marine_control_interfaces/ControlSet` | range and transmit controls, for `rqt_marine_control` |
| `debug/raw`, `debug/raw_status`, `debug/raw_config` | `std_msgs/UInt8MultiArray` | raw packets, only with `debug_raw:=true` |
| `/diagnostics` | `diagnostic_msgs/DiagnosticArray` | `garmin_sidescan: imagery` and `garmin_sidescan: transmit` |

The imagery, `nadir_depth`, `water_temperature` and `debug/*` topics are
best-effort.

Subscribed: `control/change` (`marine_control_interfaces/ControlValue`),
control changes from `rqt_marine_control`.

Service: `set_transmit` (`std_srvs/SetBool`), turn transmit on or off.

### Parameters

| Parameter | Default | Notes |
|-----------|---------|-------|
| `gcv_ip` | `172.16.3.0` | the sonar's address; see [Connecting the computer](#connecting-the-computer) for finding it |
| `iface_ip` | `''` | the computer's Marine Network address; set it on a computer with more than one network |
| `frame_id` | `garmin_sidescan` | base of the per-channel frame names (see [Sensor frames](#sensor-frames-tf)) |
| `device` | `auto` | `auto` tells a GCV-10 from a GCV-20 from the imagery; `gcv20` or `gcv10` forces it |
| `port_channels` / `stbd_channels` / `down_channels` | `[0]` / `[1]` / `[2]` | which sonar channels feed which topic. The defaults are the GCV-20's; our GCV-10 used port `[3]` and starboard `[1]` |
| `range_m` | `0.0` | range in metres. `0` at startup leaves the sonar's range as it is; at runtime the value must be within `range_min_m`..`range_max_m` |
| `range_min_m` / `range_max_m` | `1.0` / `60.0` | allowed range; a value outside it is rejected |
| `transmit_on_startup` | `false` | start transmitting when the node starts. Only with the transducer in the water (see [Transmit safety](#transmit-safety)) |
| `debug_raw` | `false` | publish raw packets for later decoding (see [Recording](#recording)); settable at runtime |
| `sound_speed` | `1500.0` | the sound speed the sonar assumes, in m/s; see [Message contents](#message-contents) |
| `freq_port_hz` / `freq_stbd_hz` / `freq_down_hz` | `0.0` | override the published frequency; `0.0` uses the built-in value for the model |
| `nadir_frame_id` | `''` | frame for `nadir_depth`; empty means `<frame_id>_nadir` |
| `nadir_beam_width_rad` | `0.0` | `field_of_view` for `nadir_depth` |
| `sample_rate_hz` | `0.0` | last-resort sample rate when the ping gives no range; `0` = unavailable |
| `control_port` | `50227` | the sonar's TCP command port |
| `mcast_group` / `mcast_port` | `239.254.2.1` / `50220` | the imagery multicast group and port |
| `filter_src` | `true` | drop imagery that doesn't come from `gcv_ip` |
| `startup_off_repeats` | `3` | how many times to send transmit off at startup |

### Operator controls

Range and transmit can be changed with `ros2 param set` (`range_m`,
`transmit`), with the `set_transmit` service, or from the
`rqt_marine_control` panel, which uses the
[`marine_control`](https://github.com/rolker/marine_control) library. To
transmit as soon as the node starts, use `transmit_on_startup`; a launch
override of `transmit` is reverted to the driver's own transmit state. The `transmit` parameter shows the
driver's own view of the transmit state; a disagreement with what the sonar
reports is a WARN on the `garmin_sidescan: transmit` diagnostic.

### Transmit safety

- **Transmit off at startup.** The node sends transmit off when it starts and
  never transmits without a command (or `transmit_on_startup`). If it can't
  reach the sonar, it reports transmit as **on**, because it can't confirm
  the sonar is off.
- **Transmit off at shutdown.** The node sends transmit off when it stops.
- **Only transmit with the transducer in the water.** The GCV seems to stop
  pinging on its own when the transducer is out of the water; we have seen
  this in the field, but not confirmed it against a Garmin spec or a recorded
  bench test. The driver does not check, so leave `transmit_on_startup` off
  unless the transducer will be submerged when the node starts.

### Sensor frames (TF)

Each channel has its own frame: `<frame_id>_port`, `<frame_id>_starboard` and
`<frame_id>_down` for the imagery (range along +Z), and `<frame_id>_nadir` for
`nadir_depth` (beam along +X, the `sensor_msgs/Range` convention).
[`urdf/garmin_sidescan.xacro`](urdf/garmin_sidescan.xacro) provides them:

```xml
<xacro:include filename="$(find garmin_sidescan)/urdf/garmin_sidescan.xacro"/>
<xacro:garmin_sidescan parent="base_link" x="0.5" y="0" z="-0.3"/>
```

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `parent` | (required) | full name of the parent link; the prefix is not added |
| `name` | `garmin_sidescan` | sensor name; matches the driver's default `frame_id` |
| `prefix` | `''` | prepended to every link and joint, e.g. `boat1/` with `frame_id:=boat1/garmin_sidescan` |
| `x`, `y`, `z` | `0` | mount position in the parent frame (m); X forward, Y port, Z up, so `z="-0.3"` is 0.3 m below the parent |
| `grazing_deg` | `35.0` | side-beam angle below horizontal, measured from field data on a GCV-20 |

The mount frame is aligned with the parent. The side-beam frames are rolled so
their +Z points `grazing_deg` below horizontal, and the down-look and nadir
frames point straight down. All mounting goes in TF; the driver has no
mounting parameters.

### Navigation

The driver itself needs no navigation. Anything that places the imagery on the
earth (mosaicking, georeferenced export) needs the vehicle's pose in TF from
your navigation stack. Our own tools use an `earth` frame for this, following
REP 105, and the example launch puts a static `earth` → `base_link` in its
place. You only need an `earth` frame if you use those tools; otherwise use
whatever global frame your setup has.

### Timestamps

The imagery carries no usable time of its own, so each scan line is stamped
with the time the computer received its first packet. The delay between the
ping and its stamp has not been measured, and there is no parameter to
correct for one. Sync the computer's clock (chrony or NTP) to the same source
as your navigation, so the sonar and the vehicle pose share one clock.

### Message contents

What the `RawSonarImage` fields carry, for anyone processing the data. The
derivations and validation are in
[`docs/driver_notes.md`](docs/driver_notes.md).

- **Samples**: one beam per message. `DTYPE_UINT16` little-endian on the
  GCV-20, `DTYPE_UINT8` on the GCV-10 side-scan. `rx_angles` and `tx_angles`
  are `0`; which side a beam looks to comes from its frame.
- **Range of each sample**: the sonar skips a short near-field zone (about
  0.1 m), so the first delivered sample is not at range 0. Sample `j` is at
  `range = sound_speed · (sample0 + j) / (2 · sample_rate)`. The scale follows
  the range of each ping, including the sonar's own auto-range changes.
- **`sound_speed`** is the sonar's assumed value (the `sound_speed` parameter,
  default 1500 m/s), not a measured one. The sonar reports range in metres, so
  this value only has to be consistent. A consumer that applies its own
  sound-speed correction must start from this value, or it corrects twice.
- **Frequency** is not in the imagery; the driver fills it in per model:

  | Model | Side-scan (SideVü) | Down-look (ClearVü) |
  |-------|--------------------|---------------------|
  | GCV-20 | 1,120 kHz | 820 kHz |
  | GCV-10 | 455 kHz | 800 kHz |

- **Beamwidths** are full −3 dB widths in radians, not half-angles.
  `rx_beamwidths` holds the across-track width (the wide fan) and
  `tx_beamwidths` the along-track width (the narrow one); that split is this
  driver's convention.

  | Model | Channel | Across-track (rx) | Along-track (tx) |
  |-------|---------|-------------------|------------------|
  | GCV-20 | port / starboard | 55° | 0.44° |
  | GCV-20 | down | 46° | 0.74° |
  | GCV-10 | all | not published | not published |

## Related tools

These live in their own repositories:

- **Live waterfall and control panel**:
  [`rqt_operator_tools`](https://github.com/rolker/rqt_operator_tools)
  (`rqt_sonar_waterfall`, `rqt_marine_control`).
- **Operator-control library**: [`marine_control`](https://github.com/rolker/marine_control).
- **Bag to XTF export**: `bag_to_xtf` in the `bag_analysis` package of
  [`marine_tools`](https://github.com/rolker/marine_tools).
- **Worked example on a vehicle** (launch wrapper, URDF mount, network notes):
  [`unh_echoboats_project11`](https://github.com/rolker/unh_echoboats_project11).

## For developers

- [`docs/gcv_protocol.md`](docs/gcv_protocol.md) is the protocol reference.
- [`docs/driver_notes.md`](docs/driver_notes.md) covers the network streams,
  the Marine Network cabling, the sensor constants, the range scale and the
  shutdown order.
- [`tools/`](tools/README.md) has the capture, replay, proxy and QA tools.
- This package was developed in
  [`rolker/marine_tools`](https://github.com/rolker/marine_tools) and moved
  here with its history. Issue and PR numbers from before the move, in the
  code, the docs and the commit history, refer to `rolker/marine_tools`.

## Attribution

The core GCV protocol, the imagery stream and the TCP command frames, was
reverse-engineered by **Dan Tauriello** and validated live on both the GCV-10
and GCV-20. `decode.py` and `commands.py` implement his findings. The status
and config decodes, the range scale and the temperature field came from later
analysis of wet recordings, checked against a multibeam and a CTD cast.

## License

BSD-3-Clause; see [LICENSE](LICENSE).
