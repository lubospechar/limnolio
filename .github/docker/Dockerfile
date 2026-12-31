ARG PYTHON_VERSION=3.14

FROM python:${PYTHON_VERSION}-slim-trixie

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        binutils \
        gdal-bin \
        libgeos-dev \
        libproj-dev \
        libpq-dev \
        gcc \
        libc6-dev \
        git \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --upgrade pip