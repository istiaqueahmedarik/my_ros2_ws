"""
LeRobot SO101 leader arm interface for ROS2.

Reads joint positions from physical SO101 arm via Feetech servo bus
using the lerobot library.
"""

import json
import numpy as np
import yaml
from pathlib import Path

try:
    from lerobot.motors.feetech.feetech import FeetechMotorsBus
    from lerobot.motors.motors_bus import Motor, MotorCalibration, MotorNormMode

    LEROBOT_AVAILABLE = True
except ImportError:
    LEROBOT_AVAILABLE = False


# Default SO101 motor names (6-DOF)
SO101_MOTOR_NAMES = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]


class LeaderArm:
    """Reads joint positions from the physical SO101 leader arm."""

    def __init__(self, config_path: str, calibration_path: str = "", port: str = ""):
        with open(config_path, "r") as f:
            self.config = yaml.safe_load(f)

        leader_cfg = self.config["leader"]
        # CLI/param port overrides the YAML config
        self.port = port if port else leader_cfg["port"]
        self.motors_cfg = leader_cfg["motors"]
        self.calibration_file = Path(
            calibration_path) if calibration_path else None
        self.bus = None

    def connect(self):
        """Open serial connection to SO101 leader arm and load calibration."""
        if not LEROBOT_AVAILABLE:
            raise RuntimeError(
                "lerobot is not installed. Install with: pip install lerobot"
            )

        motors = {}
        for name in SO101_MOTOR_NAMES:
            mcfg = self.motors_cfg[name]
            motors[name] = Motor(
                id=mcfg["id"],
                model=mcfg["model"],
                norm_mode=MotorNormMode.DEGREES,
            )

        self.bus = FeetechMotorsBus(
            port=self.port,
            motors=motors,
        )
        self.bus.connect()
        self._load_or_create_calibration()

    def _load_or_create_calibration(self):
        """Load saved calibration or create a default one."""
        if self.calibration_file and self.calibration_file.exists():
            with open(self.calibration_file, "r") as f:
                cal_data = json.load(f)
            calibration = {}
            for name, entry in cal_data.items():
                calibration[name] = MotorCalibration(
                    id=entry["id"],
                    drive_mode=entry["drive_mode"],
                    homing_offset=entry["homing_offset"],
                    range_min=entry["range_min"],
                    range_max=entry["range_max"],
                )
        else:
            calibration = {}
            for name in SO101_MOTOR_NAMES:
                mcfg = self.motors_cfg[name]
                calibration[name] = MotorCalibration(
                    id=mcfg["id"],
                    drive_mode=0,
                    homing_offset=0,
                    range_min=0,
                    range_max=4095,
                )
        self.bus.calibration = calibration

    def save_calibration(self, calibration: dict, path: Path):
        """Persist calibration to JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        cal_data = {}
        for name, mc in calibration.items():
            cal_data[name] = {
                "id": mc.id,
                "drive_mode": mc.drive_mode,
                "homing_offset": mc.homing_offset,
                "range_min": mc.range_min,
                "range_max": mc.range_max,
            }
        with open(path, "w") as f:
            json.dump(cal_data, f, indent=2)

    def read_position(self) -> np.ndarray:
        """Read all 6 SO101 joint positions in degrees.

        Returns:
            np.ndarray of shape (6,) — [shoulder_pan, shoulder_lift,
            elbow_flex, wrist_flex, wrist_roll, gripper]
        """
        if self.bus is None:
            raise RuntimeError("Not connected. Call connect() first.")

        pos_dict = self.bus.sync_read(
            "Present_Position", SO101_MOTOR_NAMES, normalize=True
        )
        return np.array(
            [pos_dict[name] for name in SO101_MOTOR_NAMES],
            dtype=np.float64,
        )

    def read_position_raw(self) -> dict:
        """Read raw (unnormalized) tick positions."""
        if self.bus is None:
            raise RuntimeError("Not connected. Call connect() first.")
        return self.bus.sync_read(
            "Present_Position", SO101_MOTOR_NAMES, normalize=False
        )

    def disconnect(self):
        """Close serial connection."""
        if self.bus is not None:
            self.bus.disconnect()
            self.bus = None
