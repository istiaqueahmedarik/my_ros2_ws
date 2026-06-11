#include <rclcpp/rclcpp.hpp>
#include <moveit/move_group_interface/move_group_interface.h>
#include <sensor_msgs/msg/joint_state.hpp>
#include <geometry_msgs/msg/point.hpp>
#include <urc26_interfaces/srv/ik_solve.hpp> // Replace with your service definition

class ArmIKService : public rclcpp::Node
{
public:
    ArmIKService() : Node("arm_ik_service", rclcpp::NodeOptions().automatically_declare_parameters_from_overrides(true))
    {
        // 3. Parameter to declare if we are visualizing (1) or just calculating (0)
        // In visualization mode, RViz updates via MoveIt.
        // In both modes, we publish to /arm_val
        this->declare_parameter<bool>("visualize", true);

        publisher_ = this->create_publisher<sensor_msgs::msg::JointState>("arm_val", 10);

        // Setup an action/service server (Using a standard generic callback conceptually here)
        // Replace IkSolve with the explicit Service struct of your package
        service_ = this->create_service<urc26_interfaces::srv::IkSolve>(
            "solve_ik",
            std::bind(&ArmIKService::handle_ik_request, this, std::placeholders::_1, std::placeholders::_2));

        RCLCPP_INFO(this->get_logger(), "IK Service 'solve_ik' Ready.");
    }

private:
    void handle_ik_request(
        const std::shared_ptr<urc26_interfaces::srv::IkSolve::Request> request,
        std::shared_ptr<urc26_interfaces::srv::IkSolve::Response> response)
    {
        bool visualize;
        this->get_parameter("visualize", visualize);

        // Create MoveGroup Interface
        moveit::planning_interface::MoveGroupInterface move_group(shared_from_this(), "arm");

        geometry_msgs::msg::Pose target_pose;
        target_pose.position.x = request->x;
        target_pose.position.y = request->y;
        target_pose.position.z = request->z;
        // Note: Assuming a fixed downward orientation for standard IK position checks, or update orientation as well
        target_pose.orientation.w = 1.0;

        move_group.setPoseTarget(target_pose);

        moveit::planning_interface::MoveGroupInterface::Plan my_plan;
        bool success = (move_group.plan(my_plan) == moveit::core::MoveItErrorCode::SUCCESS);

        if (success)
        {
            // Get the joint values of the final target state
            auto final_state = my_plan.trajectory_.joint_trajectory.points.back();

            sensor_msgs::msg::JointState js_msg;
            js_msg.header.stamp = this->now();
            js_msg.name = my_plan.trajectory_.joint_trajectory.joint_names;
            js_msg.position = final_state.positions;

            // Publish joint values to /arm_val
            publisher_->publish(js_msg);

            response->success = true;
            response->joint_angles = final_state.positions;

            // If visualization is TRUE, strictly tell MoveIt to execute in Fake hardware / RViz
            if (visualize)
            {
                RCLCPP_INFO(this->get_logger(), "Visualizing the trajectory in RViz...");
                move_group.execute(my_plan); // Sends trajectories to standard robot controllers or fake moveit controllers
            }
        }
        else
        {
            RCLCPP_ERROR(this->get_logger(), "IK Failed for (%f, %f, %f)", request->x, request->y, request->z);
            response->success = false;
        }
    }

    rclcpp::Publisher<sensor_msgs::msg::JointState>::SharedPtr publisher_;
    rclcpp::Service<urc26_interfaces::srv::IkSolve>::SharedPtr service_;
};

int main(int argc, char **argv)
{
    rclcpp::init(argc, argv);
    auto node = std::make_shared<ArmIKService>();
    rclcpp::spin(node);
    rclcpp::shutdown();
    return 0;
}