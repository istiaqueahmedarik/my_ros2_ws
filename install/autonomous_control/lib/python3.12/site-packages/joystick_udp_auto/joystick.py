"""
Joystick-to-UDP bridge node for a differential-drive rover.

Reads ``sensor_msgs/Joy`` messages, converts throttle/steering into left and
right wheel commands using differential-drive kinematics, then sends the
Arduino-compatible payload ``[left_pwm,right_pwm]`` over UDP.
"""

import socket
import sys
import time
import traceback

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Joy
from std_msgs.msg import Bool


class Joystick(Node):
    """ROS 2 node that forwards joystick data over UDP."""

    _DEFAULT_IP = "192.168.2.117"
    _DEFAULT_PORT = 5010
    _DEFAULT_JOY_TOPIC = "/joy2"
    _DEFAULT_SPEED_MODE_TOPIC = "/speed_mode"
    _DEFAULT_WHEEL_RADIUS_M = 0.11
    _DEFAULT_WHEEL_BASE_M = 0.55
    _DEFAULT_MAX_LINEAR_SPEED_MPS = 1.0
    _DEFAULT_MAX_ANGULAR_SPEED_RADPS = 2.0
    _DEFAULT_THROTTLE_AXIS = 1
    _DEFAULT_STEERING_AXIS = 0
    _DEFAULT_ENABLE_BUTTON = 0
    _DEFAULT_DEADBAND = 0.05
    _DEFAULT_COMMAND_TIMEOUT_S = 0.25
    _LOW_SPEED_SCALE = 70.0 / 95.0

    def __init__(self):
        super().__init__("joystick_node")

        try:
            self.declare_parameter("target_ip", self._DEFAULT_IP)
            self.declare_parameter("target_port", self._DEFAULT_PORT)
            self.declare_parameter("joy_topic", self._DEFAULT_JOY_TOPIC)
            self.declare_parameter(
                "speed_mode_topic",
                self._DEFAULT_SPEED_MODE_TOPIC,
            )
            self.declare_parameter("wheel_radius_m", self._DEFAULT_WHEEL_RADIUS_M)
            self.declare_parameter("wheel_base_m", self._DEFAULT_WHEEL_BASE_M)
            self.declare_parameter(
                "max_linear_speed_mps",
                self._DEFAULT_MAX_LINEAR_SPEED_MPS,
            )
            self.declare_parameter(
                "max_angular_speed_radps",
                self._DEFAULT_MAX_ANGULAR_SPEED_RADPS,
            )
            self.declare_parameter("throttle_axis", self._DEFAULT_THROTTLE_AXIS)
            self.declare_parameter("steering_axis", self._DEFAULT_STEERING_AXIS)
            self.declare_parameter("invert_throttle", False)
            self.declare_parameter("invert_steering", True)
            self.declare_parameter("enable_button", self._DEFAULT_ENABLE_BUTTON)
            self.declare_parameter("deadband", self._DEFAULT_DEADBAND)
            self.declare_parameter(
                "command_timeout_s",
                self._DEFAULT_COMMAND_TIMEOUT_S,
            )
        except Exception:
            self.get_logger().warn(
                "Failed to declare parameters; falling back to compiled defaults"
            )

        self.target_ip = self._param_str("target_ip", self._DEFAULT_IP)
        self.target_port = self._param_int("target_port", self._DEFAULT_PORT)
        self.joy_topic = self._param_str("joy_topic", self._DEFAULT_JOY_TOPIC)
        self.speed_mode_topic = self._param_str(
            "speed_mode_topic",
            self._DEFAULT_SPEED_MODE_TOPIC,
        )
        self.wheel_radius_m = max(
            self._param_float("wheel_radius_m", self._DEFAULT_WHEEL_RADIUS_M),
            1e-6,
        )
        self.wheel_base_m = max(
            self._param_float("wheel_base_m", self._DEFAULT_WHEEL_BASE_M),
            1e-6,
        )
        self.max_linear_speed_mps = max(
            self._param_float(
                "max_linear_speed_mps",
                self._DEFAULT_MAX_LINEAR_SPEED_MPS,
            ),
            1e-6,
        )
        self.max_angular_speed_radps = max(
            self._param_float(
                "max_angular_speed_radps",
                self._DEFAULT_MAX_ANGULAR_SPEED_RADPS,
            ),
            1e-6,
        )
        self.throttle_axis = self._param_int(
            "throttle_axis",
            self._DEFAULT_THROTTLE_AXIS,
        )
        self.steering_axis = self._param_int(
            "steering_axis",
            self._DEFAULT_STEERING_AXIS,
        )
        self.invert_throttle = self._param_bool("invert_throttle", False)
        self.invert_steering = self._param_bool("invert_steering", False)
        self.enable_button = self._param_int(
            "enable_button",
            self._DEFAULT_ENABLE_BUTTON,
        )
        self.deadband = max(
            0.0,
            min(1.0, self._param_float("deadband", self._DEFAULT_DEADBAND)),
        )
        self.command_timeout_s = max(
            0.0,
            self._param_float(
                "command_timeout_s",
                self._DEFAULT_COMMAND_TIMEOUT_S,
            ),
        )
        self.speed_mode_enabled = False
        self.max_wheel_speed = self._calculate_max_wheel_speed()
        self._last_joy_msg_monotonic = time.monotonic()
        self._last_sent_payload = (1500, 1500)

        self.get_logger().info(
            f"UDP target -> {self.target_ip}:{self.target_port}"
        )
        self.get_logger().info(
            "Drive geometry -> "
            f"radius={self.wheel_radius_m:.3f} m, "
            f"base={self.wheel_base_m:.3f} m, "
            f"max_linear={self.max_linear_speed_mps:.2f} m/s, "
            f"max_angular={self.max_angular_speed_radps:.2f} rad/s"
        )
        self.get_logger().info(
            "Joystick mapping -> "
            f"topic={self.joy_topic}, "
            f"speed_mode_topic={self.speed_mode_topic}, "
            f"throttle_axis={self.throttle_axis}, "
            f"steering_axis={self.steering_axis}, "
            f"enable_button={self.enable_button}"
        )

        self.sock: socket.socket | None = None
        self._create_socket()

        try:
            self.subscription = self.create_subscription(
                Joy,
                self.joy_topic,
                self._joy_callback,
                qos_profile_sensor_data,
            )
        except Exception as exc:
            self.get_logger().fatal(
                f"Could not create {self.joy_topic} subscription: {exc}"
            )

        try:
            self.speed_mode_subscription = self.create_subscription(
                Bool,
                self.speed_mode_topic,
                self._speed_mode_callback,
                10,
            )
        except Exception as exc:
            self.get_logger().fatal(
                f"Could not create {self.speed_mode_topic} subscription: {exc}"
            )

        try:
            self._reconnect_timer = self.create_timer(10.0, self._reconnect_cb)
        except Exception:
            self.get_logger().warn("Could not create reconnect timer")

        try:
            self._watchdog_timer = self.create_timer(0.05, self._command_watchdog_cb)
        except Exception:
            self.get_logger().warn("Could not create command watchdog timer")

    def _param_str(self, name: str, default: str) -> str:
        try:
            value = self.get_parameter(name).get_parameter_value().string_value
            return value if value != "" else default
        except Exception:
            return default

    def _param_int(self, name: str, default: int) -> int:
        try:
            value = self.get_parameter(name).get_parameter_value().integer_value
            return int(value)
        except Exception:
            return default

    def _param_float(self, name: str, default: float) -> float:
        try:
            value = self.get_parameter(name).value
            return float(value)
        except Exception:
            return default

    def _param_bool(self, name: str, default: bool) -> bool:
        try:
            return bool(self.get_parameter(name).get_parameter_value().bool_value)
        except Exception:
            return default

    def _create_socket(self) -> None:
        """(Re-)create the UDP socket. Never raises."""
        try:
            if self.sock is not None:
                try:
                    self.sock.close()
                except Exception:
                    pass
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setblocking(False)
            self.get_logger().info("UDP socket created")
        except Exception as exc:
            self.sock = None
            self.get_logger().error(f"Socket creation failed: {exc}")

    def _reconnect_cb(self) -> None:
        if self.sock is None:
            self.get_logger().warn("Socket is None; attempting to recreate")
            self._create_socket()

    def _command_watchdog_cb(self) -> None:
        if self.command_timeout_s <= 0.0:
            return
        if (time.monotonic() - self._last_joy_msg_monotonic) <= self.command_timeout_s:
            return
        if self._last_sent_payload != (1500, 1500):
            self.get_logger().warn("Joy timeout; sending neutral command")
            self._send_payload(1500, 1500)

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    def _apply_deadband(self, value: float) -> float:
        clamped = self._clamp(float(value), -1.0, 1.0)
        if abs(clamped) < self.deadband:
            return 0.0
        return clamped

    @staticmethod
    def _normalized_to_pwm(value: float) -> int:
        clamped = max(-1.0, min(1.0, float(value)))
        return int(round(1500.0 + (clamped * 500.0)))

    def _axis(self, msg: Joy, index: int, default: float = 0.0) -> float:
        try:
            return float(msg.axes[index])
        except (IndexError, TypeError, ValueError):
            return default

    def _button(self, msg: Joy, index: int, default: int = 0) -> int:
        try:
            return int(msg.buttons[index])
        except (IndexError, TypeError, ValueError):
            return default

    def _body_to_wheel_speed(
        self,
        linear_mps: float,
        angular_radps: float,
    ) -> tuple[float, float]:
        half_base = self.wheel_base_m * 0.5
        left = (linear_mps - (angular_radps * half_base)) / self.wheel_radius_m
        right = (linear_mps + (angular_radps * half_base)) / self.wheel_radius_m
        return left, right

    def _calculate_max_wheel_speed(self) -> float:
        candidates = []
        for linear_mps in (-self.max_linear_speed_mps, self.max_linear_speed_mps):
            for angular_radps in (
                -self.max_angular_speed_radps,
                self.max_angular_speed_radps,
            ):
                left, right = self._body_to_wheel_speed(linear_mps, angular_radps)
                candidates.extend((abs(left), abs(right)))
        return max(max(candidates, default=0.0), 1e-6)

    def _joy_callback(self, msg: Joy) -> None:
        try:
            self._process_joy(msg)
        except Exception as exc:
            self.get_logger().error(
                f"Unhandled error in joy callback: {exc}\n"
                f"{traceback.format_exc()}"
            )

    def _speed_mode_callback(self, msg: Bool) -> None:
        self.speed_mode_enabled = bool(msg.data)
        self.get_logger().debug(
            f"Speed mode -> {'full' if self.speed_mode_enabled else 'low'}"
        )

    def _process_joy(self, msg: Joy) -> None:
        self._last_joy_msg_monotonic = time.monotonic()

        if self._button(msg, self.enable_button, 0) == 0:
            self._send_payload(1500, 1500)
            return

        throttle = self._apply_deadband(self._axis(msg, self.throttle_axis))
        steering = self._apply_deadband(self._axis(msg, self.steering_axis))

        if self.invert_throttle:
            throttle *= -1.0
        if self.invert_steering:
            steering *= -1.0

        linear_mps = throttle * self.max_linear_speed_mps
        angular_radps = steering * self.max_angular_speed_radps

        left_speed, right_speed = self._body_to_wheel_speed(
            linear_mps,
            angular_radps,
        )

        left_norm = self._clamp(left_speed / self.max_wheel_speed, -1.0, 1.0)
        right_norm = self._clamp(right_speed / self.max_wheel_speed, -1.0, 1.0)

        if not self.speed_mode_enabled:
            left_norm *= self._LOW_SPEED_SCALE
            right_norm *= self._LOW_SPEED_SCALE

        left_pwm = self._normalized_to_pwm(left_norm)
        right_pwm = self._normalized_to_pwm(right_norm)

        self.get_logger().debug(
            "cmd "
            f"throttle={throttle:.3f} steering={steering:.3f} "
            f"left_pwm={left_pwm} right_pwm={right_pwm}"
        )

        self._send_payload(left_pwm, right_pwm)

    def _send_payload(self, left_pwm: int, right_pwm: int) -> None:
        payload = f"[{left_pwm},{right_pwm}]"
        print(payload)  # For visibility in logs; Arduino expects this format

        if self.sock is None:
            self.get_logger().warn("Socket is None; skipping send")
            return

        try:
            self.sock.sendto(
                payload.encode("utf-8"),
                (self.target_ip, self.target_port),
            )
            self._last_sent_payload = (left_pwm, right_pwm)
            self.get_logger().debug(f"Sent -> {payload}")
        except Exception as exc:
            self.get_logger().error(f"UDP send failed: {exc}")
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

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
    """Entry point wrapped so the process does not fail silently."""
    try:
        rclpy.init(args=args)
    except Exception as exc:
        print(f"[joystick_node] rclpy.init failed: {exc}", file=sys.stderr)
        return 1

    node = None
    try:
        node = Joystick()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(
            f"[joystick_node] Fatal error: {exc}\n{traceback.format_exc()}",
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


if __name__ == "__main__":
    sys.exit(main())
