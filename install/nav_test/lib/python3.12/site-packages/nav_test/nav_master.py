import rclpy
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
from geometry_msgs.msg import PoseStamped
import tf_transformations  # pip install tf-transformations


def main():
    rclpy.init()
    navigator = BasicNavigator()

    # 1. Wait for Nav2 to be fully active
    # Since we are using SLAM, Nav2 needs to wait for the map to start appearing
    navigator.waitUntilNav2Active()

    while rclpy.ok():
        try:
            # 2. Ask for user input
            print("\n--- Enter Target Coordinates ---")
            x = float(input("Enter X: "))
            y = float(input("Enter Y: "))
            theta = float(input("Enter Orientation (Degrees): "))

            # 3. Create a PoseStamped message
            goal_pose = PoseStamped()
            goal_pose.header.frame_id = 'map'
            goal_pose.header.stamp = navigator.get_clock().now().to_msg()

            goal_pose.pose.position.x = x
            goal_pose.pose.position.y = y

            # Convert degrees to quaternion for ROS 2
            q = tf_transformations.quaternion_from_euler(
                0, 0, theta * 0.0174533)
            goal_pose.pose.orientation.x = q[0]
            goal_pose.pose.orientation.y = q[1]
            goal_pose.pose.orientation.z = q[2]
            goal_pose.pose.orientation.w = q[3]

            # 4. Send the goal
            print(f"Navigating to: x={x}, y={y}...")
            navigator.goToPose(goal_pose)

            # 5. Monitor progress
            while not navigator.isTaskComplete():
                feedback = navigator.getFeedback()
                if feedback:
                    print(
                        f"Distance remaining: {feedback.distance_remaining:.2f} meters", end='\r')

            # 6. Check result
            result = navigator.getResult()
            if result == TaskResult.SUCCEEDED:
                print("\nGoal reached successfully!")
            elif result == TaskResult.CANCELED:
                print("\nGoal was canceled.")
            elif result == TaskResult.FAILED:
                print("\nGoal failed.")

        except ValueError:
            print("Invalid input. Please enter numbers.")
        except KeyboardInterrupt:
            break

    rclpy.shutdown()


if __name__ == '__main__':
    main()
