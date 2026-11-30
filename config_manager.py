import json
import os
from pathlib import Path

from loguru import logger


class ConfigManager:
    """Load the JSON configuration and apply environment overrides."""

    def __init__(self, config_path: str | Path = "config.json"):
        self.config_path = Path(config_path)
        self.config_data: dict = {}
        self.load_configuration()

    def load_configuration(self):
        try:
            with self.config_path.open("r", encoding="utf-8") as file:
                self.config_data = json.load(file)
        except FileNotFoundError:
            logger.info(f"Configuration file not found, creating {self.config_path}")
            self.create_default_configuration()
            return
        except json.JSONDecodeError as exc:
            logger.error(f"Invalid JSON in configuration file: {exc}")
            raise

        self._apply_environment_overrides()
        self.validate_configuration()
        logger.info(f"Configuration loaded from {self.config_path}")

    def create_default_configuration(self):
        self.config_data = {
            "network": {
                "vpn_establish_wait": 20,
                "ip_check_retries": 3,
                "ip_check_timeout": 8,
                "healthcheck_interval": 30,
                "failure_retry_delay": 60,
            },
            "session": {
                "cooldown_seconds": 3600,
                "max_connection_failures": 3,
            },
            "paths": {
                "ovpn_directory": "./openvpn",
                "log_file": "cyclevpn.log",
                "temp_directory": "/tmp",
            },
            "logging": {
                "level": "INFO",
                "rotation": "10 MB",
                "retention": "7 days",
                "format": "{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
            },
            "security": {
                "verify_ip_change": True,
            },
        }
        self._apply_environment_overrides()
        self.validate_configuration()

        with self.config_path.open("w", encoding="utf-8") as file:
            json.dump(self.config_data, file, indent=2)
            file.write("\n")

        logger.info(f"Default configuration created at {self.config_path}")

    def _apply_environment_overrides(self):
        integer_settings = {
            "VPN_ROTATION_INTERVAL": ("session", "cooldown_seconds", 1),
            "VPN_MAX_CONNECTION_FAILURES": ("session", "max_connection_failures", 1),
            "VPN_ESTABLISH_WAIT": ("network", "vpn_establish_wait", 1),
            "VPN_HEALTHCHECK_INTERVAL": ("network", "healthcheck_interval", 1),
            "VPN_FAILURE_RETRY_DELAY": ("network", "failure_retry_delay", 1),
            "IP_CHECK_RETRIES": ("network", "ip_check_retries", 1),
            "IP_CHECK_TIMEOUT": ("network", "ip_check_timeout", 1),
        }
        for name, (section, key, minimum) in integer_settings.items():
            raw_value = os.getenv(name)
            if raw_value is None:
                continue
            try:
                value = int(raw_value)
            except ValueError as exc:
                raise ValueError(f"{name} must be an integer") from exc
            if value < minimum:
                raise ValueError(f"{name} must be greater than or equal to {minimum}")
            self.config_data[section][key] = value

        path_settings = {
            "VPN_CONFIG_DIR": "ovpn_directory",
            "VPN_TEMP_DIRECTORY": "temp_directory",
            "LOG_FILE": "log_file",
        }
        for name, key in path_settings.items():
            value = os.getenv(name)
            if value is not None:
                self.config_data["paths"][key] = value

        log_level = os.getenv("LOG_LEVEL")
        if log_level:
            self.config_data["logging"]["level"] = log_level.upper()

        verify_ip_change = os.getenv("VPN_VERIFY_IP_CHANGE")
        if verify_ip_change is not None:
            normalized = verify_ip_change.strip().lower()
            if normalized not in {"1", "true", "yes", "on", "0", "false", "no", "off"}:
                raise ValueError("VPN_VERIFY_IP_CHANGE must be a boolean")
            self.config_data["security"]["verify_ip_change"] = normalized in {
                "1", "true", "yes", "on",
            }

    def validate_configuration(self):
        required_sections = ["network", "session", "paths", "logging", "security"]
        for section in required_sections:
            if section not in self.config_data:
                raise ValueError(f"Missing required configuration section: {section}")
        self.ensure_directories_exist()

    def ensure_directories_exist(self):
        Path(self.config_data["paths"]["ovpn_directory"]).mkdir(parents=True, exist_ok=True)
        Path(self.config_data["paths"]["temp_directory"]).mkdir(parents=True, exist_ok=True)

        log_file = self.config_data["paths"]["log_file"]
        if log_file:
            Path(log_file).parent.mkdir(parents=True, exist_ok=True)

    def get_network_config(self) -> dict:
        return self.config_data["network"]

    def get_session_config(self) -> dict:
        return self.config_data["session"]

    def get_paths_config(self) -> dict:
        return self.config_data["paths"]

    def get_logging_config(self) -> dict:
        return self.config_data["logging"]

    def get_security_config(self) -> dict:
        return self.config_data["security"]

    def get_cooldown_seconds(self) -> int:
        return self.config_data["session"]["cooldown_seconds"]
