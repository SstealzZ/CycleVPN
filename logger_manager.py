import sys

from loguru import logger


class LoggerManager:
    """Configure console logging and optional file logging."""

    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.setup_logging()

    def setup_logging(self):
        logging_config = self.config_manager.get_logging_config()
        paths_config = self.config_manager.get_paths_config()

        logger.remove()
        logger.add(
            sys.stderr,
            level=logging_config["level"],
            colorize=True,
            format=logging_config["format"],
        )

        log_file = paths_config["log_file"]
        if log_file:
            logger.add(
                log_file,
                level=logging_config["level"],
                rotation=logging_config["rotation"],
                retention=logging_config["retention"],
                encoding="utf-8",
                format=logging_config["format"],
            )

        logger.info("Logger initialized successfully")

    def log_and_print(self, message: str, level: str = "info"):
        getattr(logger, level)(message)

    def info(self, message: str):
        self.log_and_print(message, "info")

    def success(self, message: str):
        self.log_and_print(message, "success")

    def warning(self, message: str):
        self.log_and_print(message, "warning")

    def error(self, message: str):
        self.log_and_print(message, "error")

    def debug(self, message: str):
        self.log_and_print(message, "debug")
