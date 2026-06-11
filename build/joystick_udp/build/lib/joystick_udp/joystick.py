"""
Joystick-to-UDP bridge node.

Reads sensor_msgs/Joy messages, maps axes/buttons to integer PWM-style
values (1000-2000) and sends them as a UDP datagram.

Designed to be **completely error-safe** — every external interaction
(socket creation, parameter access, message parsing, network send) is
wrapped so the node stays alive no matter what happens at runtime.
"""

import socket
import sys
import traceback

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Joy


class Joystick(Node):
    """ROS 2 node that forwards joystick data over UDP."""

    # Fallbacks used when parameter declaration itself fails
    _DEFAULT_IP = "192.168.2.177"
    _DEFAULT_PORT = 5010

    def __init__(self):
        super().__init__('joystick_node')

        # ---- parameters (safe) ------------------------------------------------
        try:
            self.declare_parameter('target_ip', self._DEFAULT_IP)
            self.declare_parameter('target_port', self._DEFAULT_PORT)
        except Exception:
            self.get_logger().warn(
                'Failed to declare parameters — using compiled defaults'
            )

        self.target_ip: str = self._param_str('target_ip', self._DEFAULT_IP)
        self.target_port: int = self._param_int('target_port', self._DEFAULT_PORT)

        self.get_logger().info(
            f'UDP target  →  {self.target_ip}:{self.target_port}'
        )

        # ---- UDP socket (safe) -------------------------------------------------
        self.sock: socket.socket | None = None
        self._create_socket()

        # ---- subscription (safe) -----------------------------------------------
        try:
            self.subscription = self.create_subscription(
                Joy,
                '/joy2',
                self._joy_callback,
                qos_profile_sensor_data,
            )
        except Exception as exc:
            self.get_logger().fatal(
                f'Could not create /joy subscription: {exc}'
            )
            # Without the subscription there is nothing to do, but we still
            # keep the node alive so it shows up in `ros2 node list` and can
            # be diagnosed remotely.

        # ---- reconnect timer (recreate socket every 10 s if it is dead) --------
        try:
            self._reconnect_timer = self.create_timer(10.0, self._reconnect_cb)
        except Exception:
            self.get_logger().warn('Could not create reconnect timer')

    # ------------------------------------------------------------------
    # helpers — parameter access
    # ------------------------------------------------------------------
    def _param_str(self, name: str, default: str) -> str:
        try:
            val = self.get_parameter(name).get_parameter_value().string_value
            return val if val else default
        except Exception:
            return default

    def _param_int(self, name: str, default: int) -> int:
        try:
            val = self.get_parameter(name).get_parameter_value().integer_value
            return int(val) if val else default
        except Exception:
            return default

    # ------------------------------------------------------------------
    # helpers — socket management
    # ------------------------------------------------------------------
    def _create_socket(self) -> None:
        """(Re-)create the UDP socket.  Never raises."""
        try:
            if self.sock is not None:
                try:
                    self.sock.close()
                except Exception:
                    pass
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setblocking(False)
            self.get_logger().info('UDP socket created')
        except Exception as exc:
            self.sock = None
            self.get_logger().error(f'Socket creation failed: {exc}')

    def _reconnect_cb(self) -> None:
        """Periodic callback — recreates the socket if it is ``None``."""
        if self.sock is None:
            self.get_logger().warn('Socket is None — attempting to recreate …')
            self._create_socket()

    # ------------------------------------------------------------------
    # helpers — value mapping
    # ------------------------------------------------------------------
    @staticmethod
    def _map(value: float) -> int:
        """Map a joystick axis value from [-1.0, 1.0] → [1000, 2000]."""
        try:
            clamped = max(-1.0, min(1.0, float(value)))
            return int((clamped - (-1.0)) * (2000 - 1000) / (1.0 - (-1.0)) + 1000)
        except Exception:
            return 1500  # safe neutral

    # ------------------------------------------------------------------
    # main callback
    # ------------------------------------------------------------------
    def _joy_callback(self, msg: Joy) -> None:
        """Process incoming Joy message and send UDP datagram."""
        try:
            self._process_joy(msg)
        except Exception as exc:
            self.get_logger().error(
                f'Unhandled error in joy callback: {exc}\n'
                f'{traceback.format_exc()}'
            )

    def _process_joy(self, msg: Joy) -> None:
        # --- safe access helpers ------------------------------------------------
        def axis(index: int, default: float = 0.0) -> float:
            try:
                return float(msg.axes[index])
            except (IndexError, TypeError, ValueError):
                return default

        def button(index: int, default: int = 0) -> int:
            try:
                return int(msg.buttons[index])
            except (IndexError, TypeError, ValueError):
                return default

        # --- safety switch (button 0) ------------------------------------------
        

        # --- read & map axes ---------------------------------------------------
        linear  = self._map(-1.0*axis(0)) 
        angular = self._map(-1.0*axis(1))
        arm1    = self._map(axis(3))
        arm2    = self._map(axis(2))
        sd      = self._map(axis(6))
        sc      = self._map(axis(5))
        s2      = self._map(axis(4))

        # --- gripper logic -----------------------------------------------------
        se = button(2)
        sa = button(4)
        if se == 1:
            gripper = 2000 if sa == 1 else 1000
        else:
            gripper = 1500
        print(sa,se,gripper)
        # --- build & send message ----------------------------------------------
        payload = (
            f"JOYSTICK:[0{linear},1{angular},2{arm1},3{arm2},"
            f"4{sd},5{sc},6{gripper},7{s2}]"
        )
        sf = button(0)
        if sf == 0:
            payload = (
                f"JOYSTICK:[0{1500},1{1500},2{1500},3{1500},"
                f"4{1500},5{1500},6{1500},7{1500}]"
            )

        print(payload)
        self.get_logger().debug(payload)

        if self.sock is None:
            self.get_logger().warn('Socket is None — skipping send')
            return

        try:
            self.sock.sendto(
                payload.encode('utf-8'),
                (self.target_ip, self.target_port),
            )
            self.get_logger().debug(f'Sent → {self.target_ip}:{self.target_port}')
        except Exception as exc:
            self.get_logger().error(f'UDP send failed: {exc}')
            # Mark socket dead so the reconnect timer recreates it
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    # ------------------------------------------------------------------
    # cleanup
    # ------------------------------------------------------------------
    def destroy_node(self) -> None:
        try:
            if self.sock is not None:
                self.sock.close()
        except Exception:
            pass
        try:
            super().destroy_node()
        except Exception:
            pass


def main(args=None):
    """Entry point — fully wrapped so the process never crashes silently."""
    try:
        rclpy.init(args=args)
    except Exception as exc:
        print(f'[joystick_node] rclpy.init failed: {exc}', file=sys.stderr)
        return 1

    node = None
    try:
        node = Joystick()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(
            f'[joystick_node] Fatal error: {exc}\n{traceback.format_exc()}',
            file=sys.stderr,
        )
    finally:
        try:
            if node is not None:
                node.destroy_node()
        except Exception:
            pass
        try:
            rclpy.shutdown()
        except Exception:
            pass

    return 0


if __name__ == '__main__':
    sys.exit(main())
