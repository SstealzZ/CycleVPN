FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.15.2-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install --yes --no-install-recommends openvpn iptables iproute2 \
    && rm -rf /var/lib/apt/lists/* \
    && if ! id -u openvpn >/dev/null 2>&1; then \
        useradd --system --no-create-home --shell /usr/sbin/nologin openvpn; \
    fi

WORKDIR /app

COPY --from=uv /uv /uvx /bin/
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-cache

COPY main.py config_manager.py logger_manager.py kill_switch.py vpn_manager.py transmission_config.py ./
COPY config.json ./
COPY openvpn ./openvpn

CMD ["uv", "run", "--locked", "--no-sync", "python", "main.py"]
