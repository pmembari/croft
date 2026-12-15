# syntax=docker/dockerfile:1
# Same Rocky Linux 9 + Hatch wheel + nonroot runtime pattern as tui-platform.
ARG ROCKY_IMAGE=rockylinux:9-minimal
FROM ${ROCKY_IMAGE} AS builder
RUN microdnf -y update && microdnf -y install python3.12 python3.12-pip ca-certificates && microdnf clean all
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src/croft_python ./src/croft_python
COPY assets/extensions ./assets/extensions
RUN python3.12 -m pip wheel --no-cache-dir --wheel-dir /wheels . && \
    python3.12 -m venv /opt/venv && \
    /opt/venv/bin/pip install --no-index --find-links=/wheels croft-python && \
    /opt/venv/bin/pip check && \
    /opt/venv/bin/croft --help

FROM ${ROCKY_IMAGE} AS runtime
RUN microdnf -y update && microdnf -y install python3.12 ca-certificates git && microdnf clean all && \
    mkdir -p /workspace /home/croft && chown 2000:2000 /home/croft
COPY --from=builder /opt/venv /opt/venv
ENV HOME=/home/croft PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TERM=xterm-256color
USER 2000:2000
WORKDIR /workspace
ENTRYPOINT ["croft"]
CMD ["."]
