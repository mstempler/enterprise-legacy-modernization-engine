FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends gcc gnucobol3 libc6-dev python3 && rm -rf /var/lib/apt/lists/*
WORKDIR /baseline
ENTRYPOINT ["python3", "-B", "-m", "reference.verify"]
