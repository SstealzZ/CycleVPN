import json
import os
import tempfile
from pathlib import Path


class TransmissionConfigManager:
    """Merge environment settings into Transmission's settings.json."""

    def __init__(self, logger_manager):
        self.logger = logger_manager
        config_dir = Path(os.getenv("TRANSMISSION_CONFIG_DIR", "/transmission-config"))
        self.settings_path = config_dir / "settings.json"

    def write_settings(self):
        settings = self._load_existing_settings()
        settings.update(self._standard_settings())

        extra_settings = os.getenv("TRANSMISSION_EXTRA_SETTINGS", "").strip()
        if extra_settings:
            try:
                extra = json.loads(extra_settings)
            except json.JSONDecodeError as exc:
                raise ValueError("TRANSMISSION_EXTRA_SETTINGS must contain valid JSON") from exc
            if not isinstance(extra, dict):
                raise ValueError("TRANSMISSION_EXTRA_SETTINGS must be a JSON object")
            settings.update(extra)

        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_path = tempfile.mkstemp(
            dir=self.settings_path.parent,
            prefix=".settings-",
            suffix=".json",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(settings, file, indent=2, sort_keys=True)
                file.write("\n")
            os.replace(temporary_path, self.settings_path)
        except Exception:
            Path(temporary_path).unlink(missing_ok=True)
            raise

        self.logger.info(f"Transmission settings written to {self.settings_path}")

    def _load_existing_settings(self) -> dict:
        if not self.settings_path.exists():
            return {}
        try:
            with self.settings_path.open("r", encoding="utf-8") as file:
                settings = json.load(file)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in {self.settings_path}") from exc
        if not isinstance(settings, dict):
            raise ValueError(f"{self.settings_path} must contain a JSON object")
        return settings

    def _standard_settings(self) -> dict:
        return {
            "download-dir": self._path("TRANSMISSION_DOWNLOAD_DIR", "/downloads/complete"),
            "incomplete-dir": self._path("TRANSMISSION_INCOMPLETE_DIR", "/downloads/incomplete"),
            "incomplete-dir-enabled": self._boolean("TRANSMISSION_INCOMPLETE_ENABLED", True),
            "watch-dir": self._path("TRANSMISSION_WATCH_DIR", "/watch"),
            "watch-dir-enabled": self._boolean("TRANSMISSION_WATCH_ENABLED", True),
            "ratio-limit": self._number("TRANSMISSION_RATIO_LIMIT", 2.0),
            "ratio-limit-enabled": self._boolean("TRANSMISSION_RATIO_LIMIT_ENABLED", False),
            "speed-limit-down": self._integer("TRANSMISSION_DOWNLOAD_SPEED_KB_S", 0),
            "speed-limit-down-enabled": self._boolean("TRANSMISSION_DOWNLOAD_SPEED_ENABLED", False),
            "speed-limit-up": self._integer("TRANSMISSION_UPLOAD_SPEED_KB_S", 0),
            "speed-limit-up-enabled": self._boolean("TRANSMISSION_UPLOAD_SPEED_ENABLED", False),
            "peer-limit-global": self._integer("TRANSMISSION_MAX_PEERS_GLOBAL", 200),
            "peer-limit-per-torrent": self._integer("TRANSMISSION_MAX_PEERS_PER_TORRENT", 50),
            "port-forwarding-enabled": self._boolean("TRANSMISSION_PORT_FORWARDING_ENABLED", False),
            "dht-enabled": self._boolean("TRANSMISSION_DHT_ENABLED", True),
            "pex-enabled": self._boolean("TRANSMISSION_PEX_ENABLED", True),
            "lpd-enabled": self._boolean("TRANSMISSION_LPD_ENABLED", False),
        }

    @staticmethod
    def _boolean(name: str, default: bool) -> bool:
        raw_value = os.getenv(name)
        if raw_value is None:
            return default
        normalized = raw_value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
        raise ValueError(f"{name} must be a boolean")

    @staticmethod
    def _integer(name: str, default: int) -> int:
        raw_value = os.getenv(name)
        if raw_value is None:
            return default
        try:
            value = int(raw_value)
        except ValueError as exc:
            raise ValueError(f"{name} must be an integer") from exc
        if value < 0:
            raise ValueError(f"{name} must be greater than or equal to 0")
        return value

    @staticmethod
    def _number(name: str, default: float) -> float:
        raw_value = os.getenv(name)
        if raw_value is None:
            return default
        try:
            value = float(raw_value)
        except ValueError as exc:
            raise ValueError(f"{name} must be a number") from exc
        if value < 0:
            raise ValueError(f"{name} must be greater than or equal to 0")
        return value

    @staticmethod
    def _path(name: str, default: str) -> str:
        value = os.getenv(name, default)
        if not Path(value).is_absolute():
            raise ValueError(f"{name} must be an absolute container path")
        return value
