# garmin_sidescan

ROS 2 driver for the Garmin GCV-10 / GCV-20 sidescan sonar (Garmin Marine
Network). It decodes the imagery multicast into
`marine_acoustic_msgs/RawSonarImage` and owns transmit and range control over
the GCV TCP command port. A Garmin chartplotter is still needed to power up
and wake the Marine Network; once it has, **this node performs all sonar
control.**

The repository holds the driver, the sensor frame description
(`urdf/garmin_sidescan.xacro`), an example launch that runs without a vehicle
stack, the protocol reference ([`docs/gcv_protocol.md`](docs/gcv_protocol.md))
and the capture and proxy tools under [`tools/`](tools/README.md). The core GCV
protocol was reverse-engineered by **Dan Tauriello**; see
[Protocol provenance and attribution](#protocol-provenance-and-attribution).

ROS 2 Jazzy, `ament_python`. Branch `jazzy`.

## Supported hardware

| Unit | Status | Notes |
|------|--------|-------|
| **GCV-20** with a **GT34UHD-TM** transducer | used in survey (2026) | 16-bit samples; SideVü (port/starboard) ~1120 kHz, ClearVü (down) ~820 kHz. The beamwidths the driver publishes are the GT34UHD-TM's (see [Sensor constants](#sensor-constants)); with another transducer, check them |
| **GCV-10** | decode validated on survey and bench captures | 8-bit side-scan samples, 16-bit down-look (water column); TVG/interference commands exist but are not exposed; beamwidths not populated (spec unconfirmed) |

`device: auto` (the default) tells the two generations apart from the imagery
stream itself. Both need a Garmin chartplotter on the same Marine Network (see
[the chartplotter requirement](#network-and-the-chartplotter-requirement)).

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

## Quick start: the example launch

```bash
ros2 launch garmin_sidescan example.launch.py \
    gcv_ip:=<GCV IP> iface_ip:=<host Marine-Network IP>
```

[`launch/example.launch.py`](launch/example.launch.py) runs the driver with its
default `frame_id` (`garmin_sidescan`), `robot_state_publisher` on
[`urdf/example.urdf.xacro`](urdf/example.urdf.xacro) (a bare `base_link` with
the sensor frames 0.5 m forward and 0.3 m down), and a static identity
`earth` → `base_link` that stands in for navigation. Its `prefix` and `name`
arguments (default empty and `garmin_sidescan`) set the frame prefix and sensor
name for the xacro, the static transform and the driver's `frame_id` together,
e.g. `prefix:=boat1/`. Transmit stays **off** until you turn it on:

```bash
# transmit on (transducer in the water; see Transmit safety)
ros2 service call /garmin_sidescan/set_transmit \
    std_srvs/srv/SetBool "{data: true}"

# set range
ros2 param set /garmin_sidescan range_m 12.0
```

With no GCV on the network the node still starts and the frames resolve, but
it cannot confirm the sonar is off. Expect a WARN `GCV command send failed` for
each startup OFF attempt, then ERROR `startup: could not assert transmit OFF
(GCV unreachable?)`; `transmitting` reads `true`, the `status` line says
`tx=ON`, and the `garmin_sidescan: imagery` diagnostic is ERROR (`transmitting
but no imagery received`). That is the driver being cautious about a sonar it
cannot reach, not a fault. No imagery is published.
[`launch/garmin_sidescan.launch.py`](launch/garmin_sidescan.launch.py)
is the driver alone (no frames), for a vehicle that brings its own description;
override `gcv_ip` / `iface_ip` / `frame_id`. A vehicle normally wraps one of
these in its own launch to set the namespace and frame prefix;
[`unh_echoboats_project11`](https://github.com/rolker/unh_echoboats_project11)
is a worked example of that wiring on a survey boat.

## Network and the chartplotter requirement

Garmin Marine Network: a flat `172.16.0.0/16` LAN; devices self-assign IPs (last
two IP octets mirror the MAC). Every frame is `<2-byte magic> 00 00` +
LE-length(4) + payload. The GCV **will not run without a Garmin chartplotter**
present — the master asserts a hardware enable (not Wake-on-LAN) and a ~1 Hz
keepalive that sustains pinging.

```
                         Garmin Marine Network (172.16/16)
  ┌────────────────────┐                                   ┌─────────────────────┐
  │  GCV sonar          │   multicast (we listen)           │ GPSMAP chartplotter │
  │  172.16.3.0 (GCV20) │ ───────────────────────────────► │ 172.16.6.64 (master)│
  │  .3.196 (GCV10)     │  239.254.2.1:50220  eb07 imagery  │ • HW wake/enable    │
  │                     │                     d807 markers  │ • 1 Hz keepalive    │
  │                     │  239.254.2.2:50050  8e03 status   │   (d107 → :50220)   │
  │                     │     (tx flag)                     │ • CDP config (ping  │
  │                     │ ◄──── 239.254.2.11:51000 ───────  │   schedule; no      │
  │                     │       e5/e7 08 CDP config         │   range field)      │
  │   TCP :50227  ◄─────┼───────────────────────────────────────────┐           │
  └────────────────────┘   d2 07 ef be  command frames              │           │
                           (transmit / range / TVG …)               │           │
                                                          ┌─────────┴──────────┐ │
                                                          │  THIS driver (host)│ │
                                                          │ • join :50220 imagery (decode → RawSonarImage)
                                                          │ • TCP :50227 control (transmit/range)
                                                          │ • debug_raw: also capture :50050 + :51000
                                                          │ • relies on chartplotter for wake+keepalive
                                                          └────────────────────┘
```

**Streams from the sonar (multicast, listen-only):** imagery `239.254.2.1:50220`
(`eb07` data + `d807` markers, ~540 pkt/s, 3 channels), status
`239.254.2.2:50050` (`8e03`: transmit flag; it carries no depth, which comes
from the imagery sub-header). **Config** the chartplotter broadcasts on
`239.254.2.11:51000` (`e5/e7 08` named key/value "CDP": ping-schedule records;
no range field, see `docs/gcv_protocol.md` §4.5). **Control to the sonar:** unicast TCP `172.16.3.0:50227`
(`d2 07 ef be` frames — transmit/range on both generations; TVG/interference
GCV-10 only) — the path this driver uses, sidestepping CDP. With `debug_raw` on, the driver also
captures the `:50050` and `:51000` streams so a wet run is fully re-decodable
offline.

### Connecting a computer to the Marine Network

Don't plug a computer's network port straight into a GCV or chartplotter
port. Put a Garmin **Marine Network PoE isolation coupler (010-10580-10)**
between the Marine Network and the non-Garmin device.

The GCV-10 and GCV-20 are legacy Garmin Marine Network devices (RJ45 ports).
Legacy Marine Network cables use two twisted pairs for data and two for a
power-on signal (Garmin, *Technical Reference for Garmin BlueNet Network
Technology*, Dec 2023, p. 1). The cables are crossovers with all four pairs
populated: orange and green (pins 1/2, 3/6) swap between the two ends, while
blue (4/5) and brown (7/8) run straight through (Garmin, *Marine Ethernet
Installation Instructions*, 190-00489-00). The power-on pairs are the hardware
enable mentioned above, and they are why every GCV port goes dead when the
chartplotter is unplugged.

Garmin requires the isolation coupler when an IP camera connects to a legacy
Marine Network chartplotter or GMS 10 switch, and warns that leaving it out
"can damage the Garmin devices, the camera, or both" (same reference, p. 11).
A computer's network port is not a PoE device, but it may still disturb the
power-on pairs. A gigabit port uses all four pairs, while 100 Mbit uses only
the two data pairs. We have seen a gigabit port fail to work plugged into a
GCV where another host's port worked. Gigabit driving the power-on pairs is
the likely cause, but this has not been confirmed. To check, force the port to
100 Mbit (`ethtool -s <if> speed 100 duplex full autoneg off`) and retry.


## Power and mounting

Power the GCV, the transducer and the chartplotter as Garmin's installation
instructions describe. The GCV only runs while a chartplotter on the Marine
Network asserts the power-on pairs (above), so the chartplotter must be powered
whenever the sidescan is wanted. Mount the transducer as Garmin's instructions
specify; the driver does not need to know where it is, because mounting lives
in TF (next section).

## Sensor frames (TF)

Each channel publishes its own `frame_id`: `<frame_id>_port`,
`<frame_id>_starboard` and `<frame_id>_down` for the imagery (range along +Z)
and `<frame_id>_nadir` for `nadir_depth` (beam along +X, the
`sensor_msgs/Range` convention). [`urdf/garmin_sidescan.xacro`](urdf/garmin_sidescan.xacro)
provides these frames:

```xml
<xacro:include filename="$(find garmin_sidescan)/urdf/garmin_sidescan.xacro"/>
<xacro:garmin_sidescan parent="base_link" x="0.5" y="0" z="-0.3"/>
```

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `parent` | (required) | full name of the parent link; the prefix is not added |
| `name` | `garmin_sidescan` | sensor name; matches the driver's default `frame_id` |
| `prefix` | `''` | prepended to every link and joint, e.g. `boat1/` with `frame_id:=boat1/garmin_sidescan` |
| `x`, `y`, `z` | `0` | mount position in the parent frame (m) |
| `grazing_deg` | `35.0` | side-beam depression below horizontal, measured from field data on a GCV-20 |

The mount frame is aligned with the parent (X forward, Y port, Z up); the side
beams are rolled so their +Z points `grazing_deg` below horizontal, and the
down-look and nadir frames point straight down. Mounting, including a
non-traditional install, lives entirely in TF, never in the driver.
`test/test_xacro.py` checks the frame names and the beam axes.

## Navigation the rest of the chain needs

The driver itself needs no navigation. Anything that places the imagery on the
earth (mosaicking, georeferenced export, a georeferenced waterfall) needs the
vehicle's pose as TF from `earth` to `base_link`, published by your navigation
stack (GNSS/INS). The example launch's
static identity transform is only a stand-in so the TF tree is complete.

## Timestamps and time sync

The imagery stream carries no usable per-ping clock, so each scan line is
stamped with the ROS receive time of its first packet. On an NTP-synced host
this is accurate to a few ms; note it is receive (not transmit) time. Run
chrony or NTP on the host, synced to the same source as your navigation, so the
sonar stamps and the vehicle pose share one clock.

## Topics

Published. All names are node-private (`~/`), so with the default node name and
no namespace they resolve to `/garmin_sidescan/<topic>`; `/diagnostics` is
absolute. The subscribed `control/change` and the `set_transmit` service are
node-private too.

| Topic | Type | Notes |
|-------|------|-------|
| `sonar_image_port` | `marine_acoustic_msgs/RawSonarImage` | side-scan port, single beam; `DTYPE_UINT16` (GCV-20, little-endian) / `DTYPE_UINT8` (GCV-10). `rx_angles`/`tx_angles` = `0` (a fixed beam has no steering); side/orientation is carried by the per-channel `frame_id` + TF. `sample_rate` is derived from the ping's **own sub-header display range (v2)** — per channel, tracks hardware auto-range — with `sample0` the gated near-field head, so a consumer recovers delivered sample `j` at `range = sound_speed·(sample0 + j)/(2·sample_rate)` (see [Range scale](#range-scale-near-field-gate-and-sound_speed)); falls back to the commanded range, then `sample_rate_hz` (see `decode.derive_sample_rate`) |
| `sonar_image_starboard` | `marine_acoustic_msgs/RawSonarImage` | side-scan starboard |
| `sonar_image_down` | `marine_acoustic_msgs/RawSonarImage` | down-look (water-column) beam; its v2 is the water-column range (≠ the side-scan swath) |
| `nadir_depth` | `sensor_msgs/Range` | per-ping bottom range from the down-look sub-header **v1** (validated against a multibeam to ~1%); beam axis = `+X` of the dedicated `<frame_id>_nadir` frame (the xacro points it down). Uncorrected for draft/tide/offsets |
| `water_temperature` | `sensor_msgs/Temperature` | transducer-surface water temperature from the `d807` telemetry marker (~0.7 Hz, deduplicated); validated against a CTD cast and a sound-velocity sensor (#37). Bags recorded with a driver from before marine_tools #37 (added 2026-06-13) do not carry it |
| `debug/raw` | `std_msgs/UInt8MultiArray` | raw imagery UDP payloads — only when `debug_raw:=true`, for offline re-decode |
| `debug/raw_status` / `debug/raw_config` | `std_msgs/UInt8MultiArray` | raw status (`:50050`) and config (`:51000`) payloads — only when `debug_raw:=true` |
| `transmitting` | `std_msgs/Bool` | latched transmit state |
| `status` | `std_msgs/String` | latched one-line status |
| `control/state` | `marine_control_interfaces/ControlSet` | operator-control set (range + transmit), published by the marine_control `ControlServer` on a 1 Hz heartbeat (RELIABLE + VOLATILE); rendered by `rqt_marine_control` |
| `/diagnostics` | `diagnostic_msgs/DiagnosticArray` | driver health, including the `garmin_sidescan: transmit` check |

Subscribed:
- `control/change` (`marine_control_interfaces/ControlValue`) — operator control
  changes applied by the marine_control `ControlServer`: it sets the bound
  `range_m` / `transmit` parameter (the node's own on-set validation runs), then
  echoes `control/state`.

Service: `set_transmit` (`std_srvs/SetBool`) — turn transmit on/off.

A proper sidescan rviz view (slant-range correction, water-column skip, draping
over terrain or a nadir-depth plane) is a separate effort.

## Operator controls (marine_control)

Range and transmit are exposed through the
[`marine_control`](https://github.com/rolker/marine_control) device-control
library: the node declares them as parameters with descriptors and
binds them to a `ControlServer`, which publishes a `ControlSet` on
`control/state` and applies inbound `ControlValue` changes on `control/change`.
`rqt_marine_control` renders the panel; a topic bridge can carry it to a remote
operator station. Changing a control at runtime is just a parameter set, so
`ros2 param set` reaches the same controls as the panel. At launch only
`range_m` takes an override (sent once at startup when above 0); transmit at
startup comes from `transmit_on_startup`, and a launch override of `transmit` is
reverted by the reconcile timer to the driver's own transmit state.

| Control | Parameter | Type | Range | Notes |
|---------|-----------|------|-------|-------|
| transmit | `transmit` | bool | — | mirrors the driver's tracked transmit state (a failed OFF reads on, a failed ON keeps the previous state), reconciled by a 0.5 s timer; not taken from the device status frame — a disagreement with that frame is a WARN on the `garmin_sidescan: transmit` diagnostic |
| range | `range_m` | float (m) | `range_min_m`..`range_max_m` | display range; `0` leaves the device default at startup. At runtime a value outside `range_min_m`..`range_max_m` (0 included) is rejected, not clamped as the old radar-style control did, and so is a change whose range command fails to send |

The TCP command protocol also supports TVG / interference frames. These are
GCV-10 only (TVG is display-side on the GCV-20), so they are **not** exposed as
operator controls; `commands.py` keeps their encoders, with byte-exact tests, as
protocol knowledge, wired to nothing.

## Transmit safety

- **Transmit OFF at startup** — the node asserts off and never pings without an
  explicit command (pairs with the chartplotter defaulting to not pinging on
  power-up).
- Transmit-off is also sent on node shutdown — **after** the driver's worker
  threads have been signalled to stop and a bounded join has been attempted,
  so it is normally the last command on the wire; the stop event itself is
  what prevents the startup thread from issuing a `transmit_on_startup` ON
  after it, even if that thread outlived the join budget. The
  joins are bounded (5 s for the whole set, the startup thread first because
  it holds the command lock the OFF needs), so a wedged socket read delays
  that OFF but can never block it; the OFF can additionally wait out one
  in-flight startup command (up to 4 s) if that thread outlived the budget.
- **No external sound-speed interlock.** The GCV stops pinging on its own when
  out of the water, so a dry transducer cannot overheat — the driver relies on
  that rather than a watchdog. This rests on a field observation (the unit stops
  pinging in air); it is **not yet** confirmed against a Garmin spec or a
  recorded bench test (see `docs/gcv_protocol.md` §4.6). **Until it is, do not
  set `transmit_on_startup:=true` or command transmit with the transducer in
  air** — startup/commanded transmit is unguarded.

## Protocol notes

Decode is validated against a real GCV-10 survey capture (see
`test/test_decode.py`). These fields are not present in the imagery stream and
are sourced separately:

- **Frequency** is not encoded in the imagery sub-header. It is filled from a
  `(generation, channel) → Hz` table (see [Sensor constants](#sensor-constants))
  once the device generation is latched, so `ping_info.frequency` is populated
  automatically for known generations. The per-channel `freq_*_hz` parameters
  (default `0.0`) override the table when set to a non-zero value; `0.0` keeps
  the table fallback (and yields `0.0` = unavailable if the generation is still
  unknown). This replaces the earlier behaviour where frequency was left at
  `0.0` unless a param was set — the table avoids forcing operators to know the
  band while still letting them override per transducer.

### Sensor constants

Frequency and beamwidths are not in the imagery stream, so the driver carries a
small table of per-generation constants (`_FREQ_HZ`, `_RX_BEAMWIDTH_RAD`,
`_TX_BEAMWIDTH_RAD` in `node.py`), applied once the generation is latched.

**Frequency** (band-centre, Hz):

| Generation | Channel | Frequency | Note |
|-----------|---------|-----------|------|
| GCV-20 | port / stbd (SideVü) | 1,120,000 | band 1,060–1,170 kHz (mid ~1,115); "1,200 kHz" is a rounded marketing label — we use ~1,120 kHz, the live 742xs readout near the band centre |
| GCV-20 | down (ClearVü) | 820,000 | band 760–880 kHz |
| GCV-10 | port / stbd (SideVü) | 455,000 | nominal Garmin spec-sheet figure |
| GCV-10 | down (ClearVü) | 800,000 | nominal Garmin spec-sheet figure |

**Beamwidths** — full −3 dB widths in **radians**, per `PingInfo.msg`. A
sidescan does no across-track beamforming, so the across-track *receive* beam's
−3 dB directivity **is** the wide fan; the along-track *transmit* beam is the
narrow resolution dimension:

- `ping_info.rx_beamwidths = [across-track full −3 dB width]` (the wide fan).
- `ping_info.tx_beamwidths = [along-track full −3 dB width]` (narrow).

Note: the **rx = across-track / tx = along-track** axis assignment is a producer
convention (the physical sidescan beam is the same array for tx and rx); it is
not derivable from `PingInfo.msg`, so a consumer averaging/comparing the two
fields should be aware of which axis each carries.

| Generation | Channel | rx (across-track) | tx (along-track) |
|-----------|---------|-------------------|------------------|
| GCV-20 | port / stbd (SideVü) | 55° (`radians(55.0)`) | 0.44° (`radians(0.44)`) |
| GCV-20 | down (ClearVü) | 46° (`radians(46.0)`) | 0.74° (`radians(0.74)`) |
| GCV-10 | — | not populated | not populated |

GCV-10 beamwidths are deliberately omitted (spec unconfirmed); the fields are
left empty (= unavailable) rather than stamped with a guess. The values are full
−3 dB widths in radians, **not** half-angles. Consumers that misread this are
fixed on their own side, not by bending the producer: CUBE read
`rx_beamwidths` as degrees until rolker/cube_bathymetry#144 (fixed by
cube_bathymetry PR#153, which normalises units once at the `Device` boundary),
and `rviz_sonar_image` treats it as a half-angle (rolker/rviz_sonar_image#9) —
consumer bugs handled in those packages.

### Range scale, near-field gate, and `sound_speed`

The GCV reports a per-ping **display range** (sub-header v2) and frames every
ping as a fixed **2048-sample line** spanning `[0, display_range]`, delivering
only the **last `n_bins`** of that grid — the first `2048 − n_bins` samples are
a gated near-field zone (~0.1 m). The driver encodes this as:

- `sample_rate = sound_speed · 2048 / (2 · display_range)` — derived from the
  full grid, and
- `sample0 = 2048 − n_bins` — the omitted near-field head.

A consumer recovers delivered sample `j` at
`range = sound_speed · (sample0 + j) / (2 · sample_rate)`, so the data starts at
the near-field offset, not at range 0. (Encoding `sample0 = 0` mis-scales every
sample — ~20 % of range at short range.) The 2048 grid is validated on the
GCV-20: the down-look bottom echo lands at the reported `bottom_range_m` only
under this geometry.

`sound_speed` here is the **device's assumed** sound speed (parameter, default
1500 m/s), used to build the scale and stamped into `ping_info.sound_speed`. The
GCV reports range in metres already, so any consistent value round-trips the
geometry; it does **not** track water temperature/salinity (the device exposes
no such setting). A downstream consumer that re-applies its own sound-speed
correction must match this parameter, or it double-corrects the range.

## Key parameters

| Parameter | Default | Notes |
|-----------|---------|-------|
| `gcv_ip` | `172.16.3.0` | GCV-20; GCV-10 = `172.16.3.196` |
| `iface_ip` | `''` | local NIC IP for the multicast join (set on multi-homed hosts) |
| `port_channels` / `stbd_channels` / `down_channels` | `[0]` / `[1]` / `[2]` | GCV-20 map; GCV-10 survey data used port=`[3]`, stbd=`[1]` |
| `freq_port_hz` / `freq_stbd_hz` / `freq_down_hz` | `0.0` | per-transducer override; `0.0` uses the generation table (see [Sensor constants](#sensor-constants)) |
| `sample_rate_hz` | `0.0` | last-resort fallback when neither the sub-header v2 nor a commanded range gives a scale; 0 = unavailable |
| `nadir_frame_id` | `''` | frame for `nadir_depth` (+X down); empty derives `<frame_id>_nadir` |
| `nadir_beam_width_rad` | `0.0` | `Range.field_of_view` for `nadir_depth` |
| `transmit_on_startup` | `false` | safe default; only enable with the transducer **submerged** — startup transmit is unguarded (see Transmit safety) |
| `sound_speed` | `1500.0` | device's assumed sound speed (m/s) used to build the `sample_rate` scale and stamped into `ping_info.sound_speed`; see Protocol notes |
| `range_m` | `0.0` | >0 commands range (settable at runtime; exposed via marine_control) |
| `range_min_m` / `range_max_m` | `1.0` / `60.0` | bounds of the range control |
| `device` | `auto` | `auto` detects GCV-10 vs GCV-20 structurally from the render-layer count (picks the echo extractor); `gcv20`/`gcv10` force it |
| `debug_raw` | `false` | publish raw UDP payloads on `debug/raw` for offline re-decode; settable at runtime |


## Status / follow-ups

- Decode validated on GCV-10 survey and bench captures and on GCV-20 wet
  captures (channel map {0,1,2}); on the GCV-20 the bottom range and the range
  scale were checked against a multibeam (`docs/gcv_protocol.md` §5).
- Not done: slant-range correction, georeferencing / mosaicking against
  navigation, and operation without a chartplotter (keepalive and wake).
- Open issues from before the move, in rolker/marine_tools: #81 (the
  chartplotter dependency), #32 (pinning auto-range over the command port) and
  #23 (no command to enable the side-scan beams on the GCV-20).

## Related tools

These work with the driver and live in their own repositories:

- **Live waterfall and control panel**:
  [`rqt_operator_tools`](https://github.com/rolker/rqt_operator_tools)
  (`rqt_sonar_waterfall`, `rqt_marine_control`). They need further source
  repositories; `garmin_sidescan.repos` lists them commented out.
- **Operator-control library**: [`marine_control`](https://github.com/rolker/marine_control).
- **Bag to XTF export**: `bag_to_xtf` in the `bag_analysis` package of
  [`marine_tools`](https://github.com/rolker/marine_tools).
- **Worked example on a vehicle** (launch wrapper, URDF mount, network notes):
  [`unh_echoboats_project11`](https://github.com/rolker/unh_echoboats_project11).

## Protocol provenance and attribution

The core GCV protocol — the imagery stream (`eb07`/`d807` render-layer model)
and the TCP command frames (transmit/range/TVG/interference) — was
reverse-engineered by **Dan Tauriello** and validated live on both the GCV-10
and GCV-20. `decode.py` and `commands.py` implement his findings with unit
tests. The status and config decodes, the range-scale geometry and the
temperature field came from later wet-capture analysis, checked against a
multibeam and a CTD cast. [`docs/gcv_protocol.md`](docs/gcv_protocol.md) is
the protocol reference: every claim there is grounded in a capture or in the
driver source, with the captures listed. Garmin documents are cited only for
cabling and the isolation coupler.

## History

This package was developed in [`rolker/marine_tools`](https://github.com/rolker/marine_tools)
and moved here with its history. Issue and PR numbers in the code, the docs and
the commit history from before the move (such as `#37`) refer to
`rolker/marine_tools`.

## License

BSD-3-Clause; see [LICENSE](LICENSE).
