import ipaddress
import os
import pwd
import subprocess
import time

import requests


class KillSwitch:
    """Restrict container egress to OpenVPN and VPN tunnels."""

    def __init__(self, config_manager, logger_manager):
        self.config_manager = config_manager
        self.logger = logger_manager
        self.network_config = config_manager.get_network_config()
        self.security_config = config_manager.get_security_config()
        self.initial_ip: str | None = None
        self.openvpn_uid: int | None = None
        self.enabled = False
        self._handshake_rules: list[list[str]] = []

    @property
    def handshake_enabled(self) -> bool:
        return bool(self._handshake_rules)

    def get_current_ip_address(self) -> str | None:
        ip_services = [
            "https://ifconfig.io/ip",
            "https://ipinfo.io/ip",
            "https://httpbin.org/ip",
            "https://api.ipify.org",
        ]

        for attempt in range(self.network_config["ip_check_retries"]):
            for service in ip_services:
                try:
                    response = requests.get(
                        service,
                        timeout=self.network_config["ip_check_timeout"],
                    )
                    response.raise_for_status()
                    if service == "https://httpbin.org/ip":
                        ip = response.json()["origin"].split(",")[0].strip()
                    else:
                        ip = response.text.strip()
                    ipaddress.ip_address(ip)
                    self.logger.debug(f"IP obtained from {service}: {ip}")
                    return ip
                except (requests.RequestException, KeyError, ValueError) as exc:
                    self.logger.debug(f"Failed to get IP from {service}: {exc}")

            if attempt < self.network_config["ip_check_retries"] - 1:
                self.logger.warning(f"IP check attempt {attempt + 1} failed, retrying...")
                time.sleep(2)

        self.logger.error("Failed to obtain IP address from all services")
        return None

    def store_initial_ip(self) -> str:
        self.initial_ip = self.get_current_ip_address()
        if not self.initial_ip:
            raise RuntimeError("Unable to determine the initial public IP address")
        self.logger.info(f"Initial IP address stored: {self.initial_ip}")
        return self.initial_ip

    def verify_vpn_connection(self) -> bool:
        if not self.security_config["verify_ip_change"]:
            return True

        current_ip = self.get_current_ip_address()
        if not current_ip:
            self.logger.error("Cannot verify VPN connection: unable to get current IP")
            return False

        is_connected = bool(self.initial_ip) and current_ip != self.initial_ip
        if is_connected:
            self.logger.success(f"VPN connection verified: IP changed to {current_ip}")
        else:
            self.logger.error(f"VPN connection failed: IP unchanged ({current_ip})")
        return is_connected

    def enable(self):
        """Install permanent egress rules before OpenVPN starts."""
        if self.enabled:
            return

        try:
            self.openvpn_uid = pwd.getpwnam("openvpn").pw_uid
            transmission_uid = int(os.getenv("PUID", "1000"))
        except KeyError as exc:
            raise RuntimeError("The openvpn system user is required") from exc
        except ValueError as exc:
            raise RuntimeError("PUID must be an integer") from exc

        if transmission_uid in {0, self.openvpn_uid}:
            raise RuntimeError("Transmission PUID must differ from 0 and the openvpn UID")

        for binary in ("iptables", "ip6tables"):
            self._run_firewall_command([binary, "--wait", "--policy", "OUTPUT", "DROP"])
            rules = [
                [binary, "--wait", "--append", "OUTPUT", "--out-interface", "lo", "--jump", "ACCEPT"],
                [
                    binary, "--wait", "--append", "OUTPUT", "--match", "conntrack",
                    "--ctstate", "ESTABLISHED,RELATED", "--jump", "ACCEPT",
                ],
                [binary, "--wait", "--append", "OUTPUT", "--out-interface", "tun+", "--jump", "ACCEPT"],
                [
                    binary, "--wait", "--append", "OUTPUT", "--match", "owner",
                    "--uid-owner", str(self.openvpn_uid), "--jump", "ACCEPT",
                ],
            ]
            for rule in rules:
                self._run_firewall_command(rule)

        self.enabled = True
        self.logger.success("Kill switch enabled: non-VPN outbound traffic is blocked")

    def allow_handshake(self):
        """Temporarily allow root-only egress until OpenVPN drops privileges."""
        if not self.enabled or self.handshake_enabled:
            return

        try:
            for binary in ("iptables", "ip6tables"):
                rule = self._handshake_rule(binary, "--insert")
                self._run_firewall_command(rule)
                self._handshake_rules.append(rule)
        except Exception:
            self.finish_handshake()
            raise

    def finish_handshake(self):
        """Remove temporary root egress after OpenVPN adopts its dedicated UID."""
        while self._handshake_rules:
            insert_rule = self._handshake_rules.pop()
            binary = insert_rule[0]
            delete_rule = self._handshake_rule(binary, "--delete")
            self._run_firewall_command(delete_rule)

    def _handshake_rule(self, binary: str, action: str) -> list[str]:
        return [
            binary, "--wait", action, "OUTPUT", "--match", "owner",
            "--uid-owner", "0", "--jump", "ACCEPT",
        ]

    def _run_firewall_command(self, command: list[str]):
        try:
            subprocess.run(command, check=True, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise RuntimeError(f"Firewall command not found: {command[0]}") from exc
        except subprocess.CalledProcessError as exc:
            details = exc.stderr.strip() or str(exc)
            raise RuntimeError(f"Unable to configure the kill switch: {details}") from exc
