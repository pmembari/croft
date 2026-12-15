# syntax=docker/dockerfile:1
ARG ROCKY_IMAGE=rockylinux:9-minimal
FROM ${ROCKY_IMAGE} AS builder
RUN microdnf -y update && microdnf -y install python3.12 python3.12-pip ca-certificates && microdnf clean all
ENV PATH=/opt/hatch/bin:$PATH UV_PYTHON_DOWNLOADS=never
RUN python3.12 -m venv /opt/hatch && /opt/hatch/bin/pip install --no-cache-dir "hatch>=1.14,<2" uv
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/croft_python ./src/croft_python
COPY assets/extensions ./assets/extensions
RUN hatch build -t wheel && \
    hatch env create prod && \
    uv pip install --python /app/envs/env_croft/bin/python --reinstall --no-deps dist/*.whl && \
    uv pip check --python /app/envs/env_croft/bin/python && \
    /app/envs/env_croft/bin/croft --help

FROM ${ROCKY_IMAGE} AS runtime
RUN microdnf -y update && microdnf -y install python3.12 ca-certificates git && microdnf clean all && \
    mkdir -p /workspace /home/croft && chown 2000:2000 /home/croft
COPY --from=builder /app/envs/env_croft /app/envs/env_croft
ENV HOME=/home/croft PATH=/app/envs/env_croft/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TERM=xterm-256color
USER 2000:2000
WORKDIR /workspace
ENTRYPOINT ["croft"]
CMD ["."]
