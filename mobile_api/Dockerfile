# Build from repo root:
#   docker build -f jarvis/mobile_api/Dockerfile -t ops-command-api .
FROM python:3.11-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/jarvis

COPY jarvis/requirements-cloud-api.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY jarvis/jarvis ./jarvis
COPY jarvis/mobile_api ./mobile_api

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/jarvis
ENV JARVIS_SKIP_DOWNLOADS_POPPS=1
ENV JARVIS_CLOUD_API=1

EXPOSE 8080

CMD ["python", "-m", "mobile_api"]

# cache bust tool-room 20260723151056

# curl payload-file fix 20260723155416

# search shows out tools 20260723160400

# fix maintenance NaT compare 20260729233427

# first year inactive 20260729234034

# recall ROI dashboard 20260818234014
