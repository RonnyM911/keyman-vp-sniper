FROM python:3.10-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml requirements.txt README.md ./
COPY src ./src

RUN pip install --no-cache-dir \
    httpx python-dotenv yt-dlp rapidocr-onnxruntime opencv-python-headless \
    && pip install --no-cache-dir --no-deps -e .

ENV TARGET_MODE=clipboard_only
ENV POLL_INTERVAL_SEC=15

CMD ["python", "-m", "keyman_sniper.cli", "watch"]
