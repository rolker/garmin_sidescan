"""
Example: the driver plus the sensor frames, without a vehicle stack.

Runs three nodes:

* ``robot_state_publisher`` with ``urdf/example.urdf.xacro``: a bare
  ``base_link`` and the sidescan frames under it (``garmin_sidescan``,
  ``_port``, ``_starboard``, ``_down``, ``_nadir``).
* ``static_transform_publisher`` ``earth`` -> ``base_link`` (identity). It
  stands in for navigation: on a vehicle, the navigation stack publishes this
  transform from GNSS/INS and the static one must not run.
* the ``garmin_sidescan`` driver with ``frame_id`` = ``<prefix><name>``
  (``garmin_sidescan`` by default) and its safe defaults: transmit stays OFF
  at startup.

The ``prefix`` and ``name`` arguments reach all three: the xacro's links,
the static transform's ``base_link`` and the driver's ``frame_id``.

With no GCV on the network the driver still starts and the frames still
resolve; it publishes no imagery and, unable to confirm the sonar is off,
reports transmitting (see the README's quick start).
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import Command, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description() -> LaunchDescription:
    gcv_ip_arg = DeclareLaunchArgument(
        'gcv_ip', default_value='172.16.3.0',
        description='GCV unit IP (GCV-20 172.16.3.0; GCV-10 ships as 172.16.3.196)')
    iface_ip_arg = DeclareLaunchArgument(
        'iface_ip', default_value='',
        description='Local NIC IP to join the imagery multicast on '
                    '(set on multi-homed hosts)')
    prefix_arg = DeclareLaunchArgument(
        'prefix', default_value='',
        description='Frame prefix for every link and the driver frame_id, e.g. boat1/')
    name_arg = DeclareLaunchArgument(
        'name', default_value='garmin_sidescan',
        description='Sensor name: the mount link and the driver frame_id')
    grazing_arg = DeclareLaunchArgument(
        'grazing_deg', default_value='35.0',
        description='Side-beam depression below horizontal (deg)')

    robot_description = ParameterValue(
        Command([
            'xacro ',
            PathJoinSubstitution([
                FindPackageShare('garmin_sidescan'), 'urdf', 'example.urdf.xacro']),
            ' grazing_deg:=', LaunchConfiguration('grazing_deg'),
            ' name:=', LaunchConfiguration('name'),
            ' prefix:=', LaunchConfiguration('prefix'),
        ]),
        value_type=str)
    base_link = [LaunchConfiguration('prefix'), 'base_link']
    frame_id = ParameterValue(
        [LaunchConfiguration('prefix'), LaunchConfiguration('name')], value_type=str)

    return LaunchDescription([
        gcv_ip_arg,
        iface_ip_arg,
        prefix_arg,
        name_arg,
        grazing_arg,
        Node(
            package='robot_state_publisher',
            executable='robot_state_publisher',
            name='robot_state_publisher',
            output='screen',
            parameters=[{'robot_description': robot_description}],
        ),
        # Stand-in for navigation; remove when a nav stack publishes earth->base_link.
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='earth_to_base_link',
            output='screen',
            arguments=['--frame-id', 'earth', '--child-frame-id', base_link],
        ),
        Node(
            package='garmin_sidescan',
            executable='garmin_sidescan',
            name='garmin_sidescan',
            output='screen',
            parameters=[{
                'gcv_ip': LaunchConfiguration('gcv_ip'),
                'iface_ip': LaunchConfiguration('iface_ip'),
                'frame_id': frame_id,
            }],
        ),
    ])
