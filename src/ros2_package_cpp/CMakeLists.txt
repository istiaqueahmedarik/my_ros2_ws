cmake_minimum_required(VERSION 3.8)
project(ros2_package_cpp)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# Find dependencies
find_package(ament_cmake REQUIRED)
find_package(rclcpp REQUIRED)
find_package(std_msgs REQUIRED)
find_package(geometry_msgs REQUIRED)

# Include directories
include_directories(include)

# Add executable
add_executable(motor_bridge_1 src/motor_bridge_1.cpp src/teensy_serial_backend.cpp)
ament_target_dependencies(motor_bridge_1 rclcpp std_msgs geometry_msgs)

# Install targets
install(TARGETS
  motor_bridge_1
  DESTINATION lib/${PROJECT_NAME})

ament_package()