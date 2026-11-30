# InternConnect API image - used by Render (runtime: docker) and Railway (Dockerfile builder).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# libmagic: real MIME-type sniffing for uploads (python-magic)
RUN apt-get update \
    && apt-get install -y --no-install-recommends libmagic1 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 app
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Build-time only values so collectstatic can import settings; real ones come from the platform.
RUN SECRET_KEY=build-only DEBUG=False DATABASE_URL=postgres://u:p@localhost:5432/db \
    python manage.py collectstatic --noinput \
    && mkdir -p /app/media /app/private_media \
    && chown -R app:app /app \
    && chmod +x /app/start.sh
USER app

ENV PORT=8000
EXPOSE 8000
CMD ["/app/start.sh"]
