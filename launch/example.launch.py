"""
Example: the driver plus the sensor frames, without a vehicle stack.

Runs three nodes:

* ``robot_state_publisher`` with ``urdf/example.urdf.xacro``: a bare
  ``base_link`` and the sidescan frames under it (``garmin_sidescan``,
  ``_port``, ``_starboard``, ``_down``, ``_nadir``).
* ``static_transform_publisher`` ``earth`` -> ``base_link`` (identity). It
  stands in for navigation: on a vehicle, the navigation stack publishes this
  transform from GNSS/INS and the static one must not run.
* the ``garmin_sidescan`` driver with its default ``frame_id``
  (``garmin_sidescan``) and its safe defaults: transmit stays OFF at startup.

With no GCV on the network the driver still starts and the frames still
resolve; it just publishes no imagery.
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
    grazing_arg = DeclareLaunchArgument(
        'grazing_deg', default_value='35.0',
        description='Side-beam depression below horizontal (deg)')

    robot_description = ParameterValue(
        Command([
            'xacro ',
            PathJoinSubstitution([
                FindPackageShare('garmin_sidescan'), 'urdf', 'example.urdf.xacro']),
            ' grazing_deg:=', LaunchConfiguration('grazing_deg'),
        ]),
        value_type=str)

    return LaunchDescription([
        gcv_ip_arg,
        iface_ip_arg,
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
            arguments=['--frame-id', 'earth', '--child-frame-id', 'base_link'],
        ),
        Node(
            package='garmin_sidescan',
            executable='garmin_sidescan',
            name='garmin_sidescan',
            output='screen',
            parameters=[{
                'gcv_ip': LaunchConfiguration('gcv_ip'),
                'iface_ip': LaunchConfiguration('iface_ip'),
                'frame_id': 'garmin_sidescan',
            }],
        ),
    ])
