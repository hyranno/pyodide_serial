FROM ubuntu

USER root
SHELL ["/bin/bash", "-c"]

RUN \
  apt-get update && \
  apt-get install -y -q --no-install-recommends \
    ca-certificates \
    curl \
    libssl-dev \
    pkg-config \
    libatomic1 \
    python3 \
    python3-venv \
    xz-utils \
  && \
# clean up
  apt-get clean && \
  rm -rf /var/lib/apt/lists/*

# uv: Python project and virtual environment manager.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# A released Firefox in /opt/firefox (Playwright's own Firefox is a patched build), for the browser checks
# with "moz-firefox". Its system libraries come with Playwright's Firefox (postCreateCommand).
RUN \
  curl -fsSL "https://download.mozilla.org/?product=firefox-latest-ssl&os=linux64&lang=en-US" \
    | tar -xJ -C /opt && \
  ln -s /opt/firefox/firefox /usr/local/bin/firefox

# arduino-cli and the ESP32 core, for the firmware of the development board.
ARG ESP32_INDEX_URL=https://espressif.github.io/arduino-esp32/package_esp32_index.json
RUN \
  curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh \
    | BINDIR=/usr/local/bin sh && \
  arduino-cli config init && \
  arduino-cli config add board_manager.additional_urls "${ESP32_INDEX_URL}" && \
  arduino-cli core update-index && \
  arduino-cli core install esp32:esp32
