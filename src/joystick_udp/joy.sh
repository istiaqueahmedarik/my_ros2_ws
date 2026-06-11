#!/bin/bash

set -e

ROS_SETUP="/opt/ros/jazzy/setup.bash"
source "$ROS_SETUP"

SESSION="joy_session"

tmux kill-session -t $SESSION 2>/dev/null || true
tmux new-session -d -s $SESSION -n joy

# Create two fixed panes
tmux split-window -h -t $SESSION:0.0
tmux select-layout -t $SESSION even-horizontal

# Track assignment
logitech_assigned=0
opentx_assigned=0

echo "Detecting joystick devices..."

output=$(ros2 run joy joy_enumerate_devices || true)

echo "$output"

while read -r line; do

    # Skip header/separator lines
    [[ "$line" =~ ^-+$ ]] && continue
    [[ "$line" =~ ^ID ]] && continue
    [[ -z "$line" ]] && continue

    # Extract fields safely
    device_id=$(echo "$line" | awk -F':' '{print $1}' | xargs)
    device_name=$(echo "$line" | awk -F':' '{print $NF}' | xargs)

    # Skip invalid parsing
    if ! [[ "$device_id" =~ ^[0-9]+$ ]]; then
        continue
    fi

    first_char=$(echo "$device_name" | cut -c1 | tr '[:lower:]' '[:upper:]')

    echo "Detected: ID=$device_id NAME=$device_name TYPE=$first_char"

    # =========================
    # Logitech -> pane 0.0
    # =========================
    if [[ "$first_char" == "L" && $logitech_assigned -eq 0 ]]; then

        echo "Assigning Logitech -> pane 0.0"

        tmux send-keys -t $SESSION:0.0 \
        "bash -c 'source $ROS_SETUP && ros2 run joy joy_node --ros-args -p device_id:=$device_id -r /joy:=/joy1'" C-m

        logitech_assigned=1
    fi

    # =========================
    # OpenTX -> pane 0.1
    # =========================
    if [[ "$first_char" == "O" && $opentx_assigned -eq 0 ]]; then

        echo "Assigning OpenTX -> pane 0.1"

        tmux send-keys -t $SESSION:0.1 \
        "bash -c 'source $ROS_SETUP && ros2 run joy joy_node --ros-args -p device_id:=$device_id -r /joy:=/joy2'" C-m

        opentx_assigned=1
    fi

done <<< "$output"

echo "Launching tmux session..."
tmux attach -t $SESSION
