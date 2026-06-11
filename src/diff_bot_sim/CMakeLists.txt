cmake_minimum_required(VERSION 3.8)
project(diff_bot_sim)

find_package(ament_cmake REQUIRED)

# Install directories
install(DIRECTORY
  launch
  config
  urdf
  worlds
  models
  DESTINATION share/${PROJECT_NAME}
)

# Install scripts
install(PROGRAMS
  scripts/spawn_obstacle.py
  DESTINATION lib/${PROJECT_NAME}
)

ament_package()
