"""
Render the sensor frame xacro and check the frames the driver stamps.

The driver publishes imagery on ``<frame_id>_port`` / ``_starboard`` /
``_down`` (range axis +Z) and ``nadir_depth`` on ``<frame_id>_nadir`` (beam
axis +X). This renders ``urdf/example.urdf.xacro`` and checks that those
frames exist, that the macro's default name matches the driver's default
``frame_id``, that every joint is fixed with the example mount offset, and
that each beam axis points where the xacro's comments say it does.
"""
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import pytest
import xacro

PKG = Path(__file__).resolve().parent.parent
EXAMPLE = PKG / 'urdf' / 'example.urdf.xacro'
SUFFIXES = ('', '_port', '_starboard', '_down', '_nadir')


def _render(**mappings):
    doc = xacro.process_file(str(EXAMPLE), mappings=mappings)
    return ET.fromstring(doc.toxml())


def _joints(robot):
    """Map child link -> (parent link, rpy) for every joint."""
    return {child: (parent, rpy)
            for child, (parent, _, _, rpy) in _joint_details(robot).items()}


def _joint_details(robot):
    """Map child link -> (parent link, joint type, xyz, rpy) for every joint."""
    out = {}
    for j in robot.iter('joint'):
        origin = j.find('origin')
        xyz = [float(v) for v in origin.get('xyz', '0 0 0').split()]
        rpy = [float(v) for v in origin.get('rpy', '0 0 0').split()]
        out[j.find('child').get('link')] = (
            j.find('parent').get('link'), j.get('type'), xyz, rpy)
    return out


def _rot(rpy):
    """URDF fixed-axis roll/pitch/yaw -> 3x3 rotation, R = Rz(y) Ry(p) Rx(r)."""
    r, p, y = rpy
    cr, sr, cp, sp, cy, sy = (math.cos(r), math.sin(r), math.cos(p),
                              math.sin(p), math.cos(y), math.sin(y))
    return [
        [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
        [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
        [-sp, cp * sr, cp * cr],
    ]


def _axis_in_mount(robot, child, axis):
    """Express a child-frame unit axis in the mount frame (one fixed joint)."""
    _, rpy = _joints(robot)[child]
    m = _rot(rpy)
    return [sum(m[i][k] * axis[k] for k in range(3)) for i in range(3)]


def _driver_default_frame_id():
    src = (PKG / 'garmin_sidescan' / 'node.py').read_text()
    m = re.search(r"declare_parameter\(\s*'frame_id',\s*'([^']+)'", src)
    assert m, 'frame_id parameter declaration not found in node.py'
    return m.group(1)


def test_default_name_matches_driver_frame_id():
    name = _driver_default_frame_id()
    links = {link.get('name') for link in _render().iter('link')}
    assert {name + s for s in SUFFIXES} <= links


def test_frames_and_tree():
    robot = _render()
    links = {link.get('name') for link in robot.iter('link')}
    assert links == {'base_link'} | {'garmin_sidescan' + s for s in SUFFIXES}
    joints = _joints(robot)
    assert joints['garmin_sidescan'][0] == 'base_link'
    for s in SUFFIXES[1:]:
        assert joints['garmin_sidescan' + s][0] == 'garmin_sidescan'


def test_prefix_applies_to_every_link():
    robot = _render(prefix='boat1/')
    links = {link.get('name') for link in robot.iter('link')}
    assert links == {'boat1/base_link'} | {
        'boat1/garmin_sidescan' + s for s in SUFFIXES}


def _close(a, b, tol=1e-3):
    return len(a) == len(b) and all(abs(x - y) < tol for x, y in zip(a, b))


def test_close_rejects_length_mismatch():
    assert not _close([], [0, 0, -1])
    assert not _close([0, 0], [0, 0, -1])


def test_joints_fixed_with_example_mount_offset():
    """Every joint is fixed; only the mount joint carries the example offset."""
    joints = _joint_details(_render())
    assert set(joints) == {'garmin_sidescan' + s for s in SUFFIXES}
    for child, (_, jtype, xyz, _) in joints.items():
        assert jtype == 'fixed', f'{child}: joint type {jtype}'
        expected = [0.5, 0.0, -0.3] if child == 'garmin_sidescan' else [0, 0, 0]
        assert _close(xyz, expected), f'{child}: xyz {xyz}'


@pytest.mark.parametrize('grazing', [35.0, 20.0])
def test_beam_axes(grazing):
    robot = _render(grazing_deg=str(grazing))
    g = math.radians(grazing)
    z, x = [0, 0, 1], [1, 0, 0]
    # Side beams: +Z depressed by grazing toward their side, +X forward.
    assert _close(_axis_in_mount(robot, 'garmin_sidescan_port', z),
                  [0, math.cos(g), -math.sin(g)])
    assert _close(_axis_in_mount(robot, 'garmin_sidescan_port', x), x)
    assert _close(_axis_in_mount(robot, 'garmin_sidescan_starboard', z),
                  [0, -math.cos(g), -math.sin(g)])
    assert _close(_axis_in_mount(robot, 'garmin_sidescan_starboard', x), x)
    # Down-look imagery: +Z down. Nadir Range: +X down.
    assert _close(_axis_in_mount(robot, 'garmin_sidescan_down', z), [0, 0, -1])
    assert _close(_axis_in_mount(robot, 'garmin_sidescan_nadir', x), [0, 0, -1])


def test_default_port_boresight_matches_documented_check():
    """The xacro's documented check: 35 deg -> [0, 0.819, -0.574]."""
    v = _axis_in_mount(_render(), 'garmin_sidescan_port', [0, 0, 1])
    assert _close(v, [0, 0.819, -0.574], tol=5e-4)
