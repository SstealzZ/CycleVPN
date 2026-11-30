import signal
import sys

from colorama import Fore, init

from config_manager import ConfigManager
from kill_switch import KillSwitch
from logger_manager import LoggerManager
from transmission_config import TransmissionConfigManager
from vpn_manager import VPNManager


class CycleVPNApplication:
    """Coordinate configuration, health monitoring, and VPN rotation."""

    def __init__(self):
        init(autoreset=True)
        try:
            self.config_manager = ConfigManager()
            self.logger_manager = LoggerManager(self.config_manager)
            self.transmission_config = TransmissionConfigManager(self.logger_manager)
            self.transmission_config.write_settings()
            self.kill_switch = KillSwitch(self.config_manager, self.logger_manager)
            self.vpn_manager = VPNManager(
                self.config_manager,
                self.logger_manager,
                self.kill_switch,
            )
            self.setup_signal_handlers()
            self.logger_manager.success("CycleVPN application initialized successfully")
        except Exception as exc:
            print(f"{Fore.RED}Failed to initialize CycleVPN: {exc}")
            sys.exit(1)

    def setup_signal_handlers(self):
        def signal_handler(_signum, _frame):
            self.logger_manager.warning("Received interrupt signal, shutting down...")
            self.shutdown()

        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)

    def display_welcome_message(self):
        welcome_message = """
        ╔══════════════════════════════════════════════════════════════╗
        ║                        CycleVPN v2.0                         ║
        ║             Docker VPN Gateway for Transmission              ║
        ╚══════════════════════════════════════════════════════════════╝
        """
        print(Fore.CYAN + welcome_message)
        self.logger_manager.info("CycleVPN Docker gateway started")

    def display_configuration_summary(self):
        session_config = self.config_manager.get_session_config()
        network_config = self.config_manager.get_network_config()
        self.logger_manager.info("Configuration Summary:")
        self.logger_manager.info(f"  • Cooldown: {session_config['cooldown_seconds']} seconds")
        self.logger_manager.info(f"  • Kill Switch: Enabled (firewall)")
        self.logger_manager.info(f"  • Max Failures: {session_config['max_connection_failures']}")
        self.logger_manager.info(f"  • VPN Timeout: {network_config['vpn_establish_wait']} seconds")

    def verify_prerequisites(self) -> bool:
        self.logger_manager.info("Verifying prerequisites...")
        ovpn_files = self.vpn_manager.discover_ovpn_files()
        if not ovpn_files:
            self.logger_manager.error("No OpenVPN configuration files found")
            return False

        try:
            self.kill_switch.store_initial_ip()
        except Exception as exc:
            self.logger_manager.error(f"Network connectivity check failed: {exc}")
            return False

        self.logger_manager.success("All prerequisites verified successfully")
        return True

    def run_application(self) -> bool:
        try:
            self.display_welcome_message()
            self.display_configuration_summary()
            if not self.verify_prerequisites():
                return False

            username, password = self.vpn_manager.get_user_credentials()
            self.kill_switch.enable()
            self.logger_manager.info("Starting VPN rotation")
            self.vpn_manager.run_continuous_vpn_rotation(username, password)
            return True
        except KeyboardInterrupt:
            self.logger_manager.info("Application stopped by user")
            return True
        except Exception as exc:
            self.logger_manager.error(f"Application error: {exc}")
            return False

    def shutdown(self):
        self.logger_manager.info("Shutting down CycleVPN...")
        try:
            self.vpn_manager.disconnect_vpn()
            self.logger_manager.success("CycleVPN shutdown completed")
        except Exception as exc:
            self.logger_manager.error(f"Error during shutdown: {exc}")
        finally:
            sys.exit(0)


def main():
    try:
        app = CycleVPNApplication()
        if not app.run_application():
            sys.exit(1)
    except Exception as exc:
        print(f"{Fore.RED}Critical error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
