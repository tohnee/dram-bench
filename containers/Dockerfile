# Build from the repository root. Nested namespaces are mandatory.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    bubblewrap libseccomp2 git ca-certificates curl python3 python3-pip \
    iverilog ngspice yosys libgl1 libglib2.0-0 libgomp1 libstdc++6 && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /opt/bench
COPY containers/worker-requirements.txt containers/
RUN python3 -m pip install --target /opt/bench/vault/deps --no-deps --require-hashes \
    --only-binary=:all: -r containers/worker-requirements.txt && \
    useradd --create-home --uid 10001 evaluator
COPY data data
COPY results results
COPY vendor vendor
COPY tools tools
COPY configs configs
USER evaluator
ENV PYTHONDONTWRITEBYTECODE=1 BENCH_DEPS=/opt/bench/vault/deps
CMD ["python3","tools/replay.py"]
