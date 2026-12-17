# Reproducible environment: builds liboqs once inside the image, so nothing needs compiling on the host.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-dev build-essential cmake git ninja-build libssl-dev ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /kit
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# First import of oqs downloads and compiles the matching liboqs C library; do it at build time.
RUN python -c "import oqs; print('liboqs', oqs.oqs_version())"
COPY *.py config.json ./
ENTRYPOINT ["python", "run_all.py"]
