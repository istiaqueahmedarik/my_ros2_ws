#!/usr/bin/env python3
"""
ROS2 node: subscribes to /lerobot topic and sends the received array
via UDP to a specified IP address and port in the format 'A:[xx,xx]'.
"""

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
import socket
import json

class LerobotUdpTx(Node):
    def __init__(self):
        super().__init__("lerobot_udp_tx")

        # Declare parameters for UDP IP and Port
        self.declare_parameter("udp_ip", "192.168.1.100")
        self.declare_parameter("udp_port", 8888)

        self.udp_ip = self.get_parameter("udp_ip").get_parameter_value().string_value
        self.udp_port = self.get_parameter("udp_port").get_parameter_value().integer_value

        self.get_logger().info(f"UDP Target IP: {self.udp_ip}")
        self.get_logger().info(f"UDP Target Port: {self.udp_port}")

        # Set up socket
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        # Subscriber
        self.subscription = self.create_subscription(
            String,
            "/lerobot",
            self.listener_callback,
            10
        )
        self.subscription  # prevent unused variable warning

    def listener_callback(self, msg):
        try:
            # msg.data is expected to be a serialized JSON array like "[12.34, -5.67, ...]"
            data_arr = json.loads(msg.data)
            
            # Format the output string: e.g. "A:[12.34,-5.67,...]" 
            array_str = ",".join(str(x) for x in data_arr)
            udp_msg = f"A:[{array_str}]"
            
            # Send via UDP
            self.sock.sendto(udp_msg.encode('utf-8'), (self.udp_ip, self.udp_port))
            
        except json.JSONDecodeError:
            self.get_logger().error(f"Failed to parse /lerobot data as JSON: {msg.data}")
        except Exception as e:
            self.get_logger().error(f"Error sending UDP: {e}")

def main(args=None):
    rclpy.init(args=args)
    node = LerobotUdpTx()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()
