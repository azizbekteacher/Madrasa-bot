FROM python:3.12-slim

WORKDIR /app

# Ishonchli signal handling uchun
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Bogʻliqliklarni oʻrnatish
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Loyihani koʻchirish
COPY . .

# SQLite fayli uchun papka (Coolify persistent storage shu yerga mount boʻladi)
RUN mkdir -p /data
VOLUME ["/data"]
ENV DB_PATH=/data/bot.db

CMD ["python", "bot.py"]
