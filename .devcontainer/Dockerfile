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
    python3 \
  && \
# clean up
  apt-get clean && \
  rm -rf /var/lib/apt/lists/*
