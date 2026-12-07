# garmin_sidescan driver notes

Detail behind the [README](../README.md), for developers and for anyone
checking the driver's output. The wire protocol itself is in
[`gcv_protocol.md`](gcv_protocol.md).

## Network streams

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

The addresses in the diagram are those of our units.

**Streams from the sonar (multicast, listen-only):** imagery `239.254.2.1:50220`
(`eb07` data + `d807` markers, ~540 pkt/s, 3 channels), status
`239.254.2.2:50050` (`8e03`: transmit flag; it carries no depth, which comes
from the imagery sub-header). **Config** the chartplotter broadcasts on
`239.254.2.11:51000` (`e5/e7 08` named key/value "CDP": ping-schedule records;
no range field, see [`gcv_protocol.md`](gcv_protocol.md) §4.5). **Control to
the sonar:** unicast TCP `<gcv_ip>:50227` (`d2 07 ef be` frames —
transmit/range on both generations; TVG/interference GCV-10 only) — the path
this driver uses, sidestepping CDP. With `debug_raw` on, the driver also
captures the `:50050` and `:51000` streams so a wet run is fully re-decodable
offline.

## Marine Network cabling

The GCV-10 and GCV-20 are legacy Garmin Marine Network devices (RJ45 ports).
Legacy Marine Network cables use two twisted pairs for data and two for a
power-on signal (Garmin, *Technical Reference for Garmin BlueNet Network
Technology*, Dec 2023, p. 1). The cables are crossovers with all four pairs
populated: orange and green (pins 1/2, 3/6) swap between the two ends, while
blue (4/5) and brown (7/8) run straight through (Garmin, *Marine Ethernet
Installation Instructions*, 190-00489-00). The power-on pairs are the hardware
enable mentioned above, and they are why every GCV port goes dead when the
chartplotter is unplugged.

Garmin requires the isolation coupler (010-10580-10) when an IP camera
connects to a legacy Marine Network chartplotter or GMS 10 switch, and warns
that leaving it out "can damage the Garmin devices, the camera, or both" (same
reference, p. 11). A computer's network port is not a PoE device, but it may
still disturb the power-on pairs. A gigabit port uses all four pairs, while
100 Mbit uses only the two data pairs. We have seen a gigabit port fail to
work plugged into a GCV where another host's port worked. Gigabit driving the
power-on pairs is the likely cause, but this has not been confirmed.

## Sensor constants

Frequency and beamwidths are not in the imagery stream, so the driver carries a
small table of per-generation constants (`_FREQ_HZ`, `_RX_BEAMWIDTH_RAD`,
`_TX_BEAMWIDTH_RAD` in `node.py`), applied once the generation is latched. The
per-channel `freq_*_hz` parameters (default `0.0`) override the frequency
table when set to a non-zero value; `0.0` keeps the table (and yields `0.0` =
unavailable if the generation is still unknown).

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

The **rx = across-track / tx = along-track** axis assignment is a producer
convention (the physical sidescan beam is the same array for tx and rx); it is
not derivable from `PingInfo.msg`, so a consumer averaging/comparing the two
fields should be aware of which axis each carries.

| Generation | Channel | rx (across-track) | tx (along-track) |
|-----------|---------|-------------------|------------------|
| GCV-20 | port / stbd (SideVü) | 55° (`radians(55.0)`) | 0.44° (`radians(0.44)`) |
| GCV-20 | down (ClearVü) | 46° (`radians(46.0)`) | 0.74° (`radians(0.74)`) |
| GCV-10 | — | not populated | not populated |

GCV-10 beamwidths are deliberately omitted (spec unconfirmed); the fields are
left empty (= unavailable) rather than stamped with a guess.

## Range scale, near-field gate, and `sound_speed`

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

The scale is per channel and per ping, so it tracks the sonar's auto-range.
The down-look's v2 is the water-column range, not the side-scan swath. When a
side-scan ping gives no display range, the driver falls back to the commanded
range, then to `sample_rate_hz` (see `decode.derive_sample_rate`). The
down-look never takes the commanded range: with no display range it gets
`sample_rate_hz`, or no scale when that is `0`.

`sound_speed` here is the **device's assumed** sound speed (parameter, default
1500 m/s), used to build the scale and stamped into `ping_info.sound_speed`. The
GCV reports range in metres already, so any consistent value round-trips the
geometry; it does **not** track water temperature/salinity (the device exposes
no such setting). A downstream consumer that re-applies its own sound-speed
correction must match this parameter, or it double-corrects the range.

## Operator controls

Range and transmit are exposed through the
[`marine_control`](https://github.com/rolker/marine_control) device-control
library: the node declares them as parameters with descriptors and binds them
to a `ControlServer`, which publishes a `ControlSet` on `control/state` (1 Hz
heartbeat, RELIABLE + VOLATILE) and applies inbound `ControlValue` changes on
`control/change`, setting the bound parameter so the node's own on-set
validation runs. A topic bridge can carry the controls to a remote operator
station. At launch only `range_m` takes an override (sent once at startup when
above 0).

| Control | Parameter | Type | Range | Notes |
|---------|-----------|------|-------|-------|
| transmit | `transmit` | bool | — | mirrors the driver's tracked transmit state (a failed OFF reads on, a failed ON keeps the previous state), reconciled by a 0.5 s timer; not taken from the device status frame — a disagreement with that frame is a WARN on the `garmin_sidescan: transmit` diagnostic. A launch override of `transmit` is reverted by the same timer |
| range | `range_m` | float (m) | `range_min_m`..`range_max_m` | display range; `0` leaves the device default at startup. At runtime a value outside `range_min_m`..`range_max_m` (0 included) is rejected, not clamped, and so is a change whose range command fails to send |

The TCP command protocol also supports TVG / interference frames. These are
GCV-10 only (TVG is display-side on the GCV-20), so they are **not** exposed as
operator controls; `commands.py` keeps their encoders, with byte-exact tests, as
protocol knowledge, wired to nothing.

## Shutdown order

On shutdown the driver sends transmit off **after** its worker threads have
been signalled to stop and a bounded join has been attempted, so the OFF is
normally the last command on the wire. The stop event itself is what prevents
the startup thread from issuing a `transmit_on_startup` ON after it, even if
that thread outlived the join budget. The joins are bounded (5 s for the whole
set, the startup thread first because it holds the command lock the OFF
needs), so a wedged socket read delays that OFF but can never block it; the
OFF can additionally wait out one in-flight startup command (up to 4 s) if
that thread outlived the budget.
