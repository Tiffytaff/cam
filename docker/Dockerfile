# cambridge in one container: the program, ffmpeg (Debian) and MediaMTX (official image).
# Build from the repository root (or the unpacked docker zip):
#   docker build -f docker/Dockerfile -t cambridge .
# or in docker/:  docker compose up -d --build

FROM bluenviron/mediamtx:1.22.1 AS mediamtx

FROM python:3.15-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tzdata \
 && rm -rf /var/lib/apt/lists/*
# MediaMTX is a single static program; cambridge starts it and writes its config
COPY --from=mediamtx /mediamtx /usr/local/bin/mediamtx
WORKDIR /app
COPY cambridge/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY cambridge/cambridge.py cambridge/cambridge.example.toml ./
ENV PYTHONUNBUFFERED=1
# RTSP for Blue Iris, FTP control, FTP passive data
EXPOSE 8554 2121 50000-50010
# /config: cambridge.toml (read only)   /data: uploads, black files, MediaMTX config, log
CMD ["python", "cambridge.py", "--terminal", "--config", "/config/cambridge.toml", "--data", "/data"]
