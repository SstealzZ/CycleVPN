import os
import random
import subprocess
import tempfile
import time
from pathlib import Path


class VPNManager:
    """Manage the OpenVPN child process and server rotation."""

    def __init__(self, config_manager, logger_manager, kill_switch):
        self.config_manager = config_manager
        self.logger = logger_manager
        self.kill_switch = kill_switch
        self.paths_config = config_manager.get_paths_config()
        self.network_config = config_manager.get_network_config()
        self.session_config = config_manager.get_session_config()
        self.healthcheck_file = Path(
            os.getenv("HEALTHCHECK_FILE", "/run/cyclevpn/healthy")
        )
        self.vpn_process: subprocess.Popen | None = None
        self.current_ovpn_file: str | None = None
        self.temp_credentials_file: str | None = None

    def discover_ovpn_files(self) -> list[str]:
        ovpn_directory = Path(self.paths_config["ovpn_directory"])
        if not ovpn_directory.exists():
            self.logger.error(f"OpenVPN directory not found: {ovpn_directory}")
            return []

        ovpn_files = sorted(
            file.name for file in ovpn_directory.glob("*.ovpn") if file.is_file()
        )
        selected_server = os.getenv("VPN_SERVER")
        if selected_server:
            if selected_server not in ovpn_files:
                self.logger.error(f"Selected OpenVPN file not found: {selected_server}")
                return []
            ovpn_files = [selected_server]

        if not ovpn_files:
            self.logger.error("No OpenVPN configuration files found")
            return []

        self.logger.info(f"Found {len(ovpn_files)} OpenVPN configuration files")
        return ovpn_files

    def get_user_credentials(self) -> tuple[str, str]:
        username = os.getenv("VPN_USERNAME")
        password = os.getenv("VPN_PASSWORD")
        if not username or not password:
            raise ValueError("VPN_USERNAME and VPN_PASSWORD must be set in .env")
        self.logger.info("VPN credentials loaded from the environment")
        return username, password

    def create_secure_temporary_credentials_file(self, username: str, password: str) -> str:
        fd, temp_file_path = tempfile.mkstemp(
            dir=self.paths_config["temp_directory"],
            prefix="cyclevpn_",
            suffix=".auth",
        )
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as temp_file:
                temp_file.write(f"{username}\n{password}\n")
            self.temp_credentials_file = temp_file_path
            self.logger.debug("Secure temporary credentials file created")
            return temp_file_path
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            Path(temp_file_path).unlink(missing_ok=True)
            raise

    def secure_cleanup_credentials(self):
        if not self.temp_credentials_file:
            return
        credentials_path = Path(self.temp_credentials_file)
        try:
            credentials_path.unlink(missing_ok=True)
            self.logger.debug("Temporary credentials file removed")
        except OSError as exc:
            self.logger.error(f"Failed to remove credentials file: {exc}")
        finally:
            self.temp_credentials_file = None

    def connect_to_vpn(self, ovpn_file: str, username: str, password: str) -> bool:
        ovpn_file_path = Path(self.paths_config["ovpn_directory"]) / ovpn_file
        if not ovpn_file_path.is_file():
            self.logger.error(f"OpenVPN configuration file not found: {ovpn_file_path}")
            return False
        if not self.kill_switch.enabled:
            raise RuntimeError("The kill switch must be enabled before OpenVPN starts")

        self.current_ovpn_file = ovpn_file
        self.logger.info(f"Connecting to VPN server using: {ovpn_file}")

        try:
            self.kill_switch.allow_handshake()
            credentials_file = self.create_secure_temporary_credentials_file(username, password)
            self.vpn_process = subprocess.Popen(
                [
                    "openvpn",
                    "--config", str(ovpn_file_path),
                    "--auth-user-pass", credentials_file,
                    "--user", "openvpn",
                    "--group", "openvpn",
                    "--mute-replay-warnings",
                ]
            )

            deadline = time.monotonic() + self.network_config["vpn_establish_wait"]
            while time.monotonic() < deadline:
                if self.vpn_process.poll() is not None:
                    self.logger.error(
                        f"OpenVPN exited with code {self.vpn_process.returncode}"
                    )
                    self.disconnect_vpn()
                    return False
                if self._openvpn_effective_uid() == self.kill_switch.openvpn_uid:
                    self.kill_switch.finish_handshake()
                    break
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))

            if self.kill_switch.handshake_enabled:
                self.logger.error("OpenVPN did not drop privileges before the timeout")
                self.disconnect_vpn()
                return False

            if self.kill_switch.verify_vpn_connection():
                self._set_healthy(True)
                self.logger.success(f"VPN connection established using {ovpn_file}")
                return True

            self.logger.error("VPN connection verification failed")
            self.disconnect_vpn()
            return False
        except Exception as exc:
            self.logger.error(f"Failed to establish VPN connection: {exc}")
            self.disconnect_vpn()
            return False
        finally:
            self.kill_switch.finish_handshake()

    def _openvpn_effective_uid(self) -> int | None:
        if self.vpn_process is None:
            return None
        try:
            status = Path(f"/proc/{self.vpn_process.pid}/status").read_text(
                encoding="utf-8"
            )
        except OSError:
            return None
        for line in status.splitlines():
            if line.startswith("Uid:"):
                return int(line.split()[1])
        return None

    def disconnect_vpn(self):
        self._set_healthy(False)
        if self.vpn_process:
            try:
                self.vpn_process.terminate()
                self.vpn_process.wait(timeout=10)
                self.logger.info("VPN connection terminated")
            except subprocess.TimeoutExpired:
                self.vpn_process.kill()
                self.vpn_process.wait(timeout=5)
                self.logger.warning("OpenVPN process force killed")
            except ProcessLookupError:
                pass
            finally:
                self.vpn_process = None

        self.secure_cleanup_credentials()
        self.current_ovpn_file = None

    def _set_healthy(self, healthy: bool):
        try:
            if healthy:
                self.healthcheck_file.parent.mkdir(parents=True, exist_ok=True)
                self.healthcheck_file.touch()
            else:
                self.healthcheck_file.unlink(missing_ok=True)
        except OSError as exc:
            self.logger.error(f"Unable to update VPN health status: {exc}")
            raise

    def _wait_for_session(self) -> bool:
        cooldown_seconds = self.config_manager.get_cooldown_seconds()
        check_interval = self.network_config["healthcheck_interval"]
        deadline = time.monotonic() + cooldown_seconds
        self.logger.info(f"VPN session active for {cooldown_seconds} seconds")

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True
            time.sleep(min(check_interval, remaining))

            if self.vpn_process is None or self.vpn_process.poll() is not None:
                self.logger.error("OpenVPN stopped unexpectedly")
                return False
            if time.monotonic() < deadline and not self.kill_switch.verify_vpn_connection():
                self.logger.error("VPN healthcheck failed")
                return False

    def run_vpn_session(self, ovpn_file: str, username: str, password: str) -> bool:
        try:
            if not self.connect_to_vpn(ovpn_file, username, password):
                self.logger.error("Failed to establish VPN connection")
                return False
            return self._wait_for_session()
        except Exception as exc:
            self.logger.error(f"Error during VPN session: {exc}")
            return False
        finally:
            self.disconnect_vpn()

    def run_continuous_vpn_rotation(self, username: str, password: str):
        ovpn_files = self.discover_ovpn_files()
        if not ovpn_files:
            raise RuntimeError("No OpenVPN files available for rotation")

        failure_count = 0
        max_failures = self.session_config["max_connection_failures"]
        retry_delay = self.network_config["failure_retry_delay"]

        try:
            while True:
                random.shuffle(ovpn_files)
                for ovpn_file in ovpn_files:
                    if self.run_vpn_session(ovpn_file, username, password):
                        failure_count = 0
                        self.logger.success(f"Completed session with {ovpn_file}")
                        continue

                    failure_count += 1
                    self.logger.error(
                        f"Session failed with {ovpn_file} (failure {failure_count})"
                    )
                    if failure_count >= max_failures:
                        self.logger.error(
                            "Maximum failures reached; keeping the kill switch active "
                            f"and retrying in {retry_delay} seconds"
                        )
                        time.sleep(retry_delay)
                        failure_count = 0
        except KeyboardInterrupt:
            self.logger.info("VPN rotation stopped by user")
        finally:
            self.disconnect_vpn()
