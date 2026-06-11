#include "rclcpp/rclcpp.hpp"
#include "geometry_msgs/msg/twist.hpp"
#include "ros2_package_cpp/teensy_serial_backend.hpp" 

class MotorBridge : public rclcpp::Node {
public:
    MotorBridge() : rclcpp::Node("motor_bridge") {
        subscription_ = this->create_subscription<geometry_msgs::msg::Twist>(
            "/cmd_vel", 10,
            std::bind(&MotorBridge::listener_callback, this, std::placeholders::_1)
        );
        teensy_.setup("/dev/ttyACM0", 115200, 500);
    }

private:
    TeensyComms teensy_;
    rclcpp::Subscription<geometry_msgs::msg::Twist>::SharedPtr subscription_;

    static int map_range(double value, double l1, double r1, int l2, int r2) {
        return static_cast<int>(l2 + (value - l1) * (r2 - l2) / (r1 - l1));
    }

    void listener_callback(const geometry_msgs::msg::Twist::SharedPtr msg) {
        double wheel_base = 0.07;  // meters
        double wheel_radius = 0.30; // meters
        double v = msg->linear.x;
        double omega = msg->angular.z;
        double left = (v - omega * wheel_base / 2);
        double right = (v + omega * wheel_base / 2);

        int left_cmd = map_range(left, -1.0, 1.0, 1000, 2000);
        int right_cmd = map_range(right, -1.0, 1.0, 1000, 2000);

        std::string cmd = "[" + std::to_string(left_cmd) + "," + std::to_string(right_cmd) + "]";
        teensy_.send_msg(cmd);
        std::string response = teensy_.send_msg(cmd);
        RCLCPP_INFO(this->get_logger(), "Sent: %s | Teensy responded: %s", cmd.c_str(), response.c_str());
    }
};

int main(int argc, char * argv[]) {
    rclcpp::init(argc, argv);
    auto node = std::make_shared<MotorBridge>();
    rclcpp::spin(node);
    rclcpp::shutdown();
    return 0;
}