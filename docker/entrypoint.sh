#!/bin/sh
set -eu

DNS_SERVER="${VPN_DNS_SERVER:-1.1.1.1}"
case "$DNS_SERVER" in
    *[!0-9A-Fa-f:.]*)
        echo "VPN_DNS_SERVER must be an IPv4 or IPv6 address" >&2
        exit 1
        ;;
esac

printf 'nameserver %s\noptions ndots:0\n' "$DNS_SERVER" > /etc/resolv.conf
exec "$@"
