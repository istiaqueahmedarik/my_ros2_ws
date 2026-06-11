#!/usr/bin/env python3
"""
Dynamic obstacle spawner for Gazebo Harmonic simulation.

Usage:
  # Spawn a box at (2, 1)
  ros2 run diff_bot_sim spawn_obstacle.py --type box --x 2.0 --y 1.0

  # Spawn a cylinder at (3, -2)
  ros2 run diff_bot_sim spawn_obstacle.py --type cylinder --x 3.0 --y -2.0

  # Spawn 5 random obstacles in the arena
  ros2 run diff_bot_sim spawn_obstacle.py --random 5

  # Remove an obstacle by name
  ros2 run diff_bot_sim spawn_obstacle.py --remove obstacle_0

  # Clear all dynamic obstacles
  ros2 run diff_bot_sim spawn_obstacle.py --clear
"""

import argparse
import os
import random
import subprocess
import sys
import time

from ament_index_python.packages import get_package_share_directory


WORLD_NAME = 'nav_test_world'
ARENA_MIN = -6.0
ARENA_MAX = 6.0
SPAWN_EXCLUSION_RADIUS = 1.5  # Don't spawn too close to origin (robot start)

# Track spawned obstacles for cleanup
_spawned_names = []


def run_gz_service(req_type, rep_type, service, request):
    """Run a gz service command and return success status."""
    cmd = [
        'gz', 'service',
        '-s', service,
        '--reqtype', req_type,
        '--reptype', rep_type,
        '--timeout', '5000',
        '--req', request,
    ]
    print(f'[spawn_obstacle] Running: {" ".join(cmd)}')
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    if result.returncode != 0:
        print(f'[spawn_obstacle] Error: {result.stderr}', file=sys.stderr)
        return False
    print(f'[spawn_obstacle] Response: {result.stdout.strip()}')
    return True


def spawn_obstacle(name, obs_type, x, y, z=0.5):
    """Spawn an obstacle model at the given position."""
    pkg_share = get_package_share_directory('diff_bot_sim')
    model_path = os.path.join(pkg_share, 'models', f'obstacle_{obs_type}', 'model.sdf')

    if not os.path.exists(model_path):
        print(f'[spawn_obstacle] Model not found: {model_path}', file=sys.stderr)
        return False

    request = (
        f'sdf_filename: "{model_path}" '
        f'pose: {{position: {{x: {x}, y: {y}, z: {z}}}}} '
        f'name: "{name}"'
    )

    service = f'/world/{WORLD_NAME}/create'
    success = run_gz_service('gz.msgs.EntityFactory', 'gz.msgs.Boolean', service, request)
    if success:
        _spawned_names.append(name)
        print(f'[spawn_obstacle] Spawned "{name}" ({obs_type}) at ({x:.2f}, {y:.2f}, {z:.2f})')
    return success


def remove_obstacle(name):
    """Remove a named entity from the simulation."""
    request = f'name: "{name}" type: 2'  # type 2 = MODEL
    service = f'/world/{WORLD_NAME}/remove'
    success = run_gz_service('gz.msgs.Entity', 'gz.msgs.Boolean', service, request)
    if success:
        print(f'[spawn_obstacle] Removed "{name}"')
    return success


def random_position():
    """Generate a random position within the arena, avoiding the robot spawn."""
    while True:
        x = random.uniform(ARENA_MIN, ARENA_MAX)
        y = random.uniform(ARENA_MIN, ARENA_MAX)
        # Don't spawn on top of the robot
        if (x**2 + y**2) > SPAWN_EXCLUSION_RADIUS**2:
            return x, y


def main():
    parser = argparse.ArgumentParser(
        description='Dynamically spawn/remove obstacles in Gazebo simulation')

    parser.add_argument('--type', choices=['box', 'cylinder'], default='box',
                        help='Obstacle type (default: box)')
    parser.add_argument('--x', type=float, default=2.0,
                        help='X position (default: 2.0)')
    parser.add_argument('--y', type=float, default=0.0,
                        help='Y position (default: 0.0)')
    parser.add_argument('--z', type=float, default=0.5,
                        help='Z position (default: 0.5)')
    parser.add_argument('--name', type=str, default=None,
                        help='Obstacle name (auto-generated if not specified)')
    parser.add_argument('--random', type=int, default=0, metavar='N',
                        help='Spawn N random obstacles')
    parser.add_argument('--remove', type=str, default=None, metavar='NAME',
                        help='Remove an obstacle by name')
    parser.add_argument('--clear', action='store_true',
                        help='Remove all previously spawned dynamic obstacles')

    args = parser.parse_args()

    # Remove mode
    if args.remove:
        remove_obstacle(args.remove)
        return

    # Clear mode
    if args.clear:
        # Try removing obstacles named obstacle_0 through obstacle_99
        for i in range(100):
            name = f'obstacle_{i}'
            remove_obstacle(name)
            time.sleep(0.1)
        return

    # Random spawn mode
    if args.random > 0:
        types = ['box', 'cylinder']
        for i in range(args.random):
            x, y = random_position()
            obs_type = random.choice(types)
            name = f'obstacle_{i}'
            spawn_obstacle(name, obs_type, x, y)
            time.sleep(0.3)  # Brief delay between spawns
        print(f'[spawn_obstacle] Spawned {args.random} random obstacles')
        return

    # Single spawn mode
    name = args.name or f'obstacle_{int(time.time()) % 10000}'
    spawn_obstacle(name, args.type, args.x, args.y, args.z)


if __name__ == '__main__':
    main()
