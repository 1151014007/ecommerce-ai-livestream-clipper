FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN --mount=type=cache,id=clip-studio-apt-archives,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=clip-studio-apt-lists,target=/var/lib/apt/lists,sharing=locked \
    rm -f /etc/apt/apt.conf.d/docker-clean \
    && sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends ffmpeg \
    && groupadd --gid 10001 clipper && useradd --uid 10001 --gid clipper --create-home clipper \
    && mkdir -p /app/.local /data/media && chown -R clipper:clipper /app /data
WORKDIR /app/backend
COPY backend/requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY --chown=clipper:clipper backend/ /app/backend/
COPY --chown=clipper:clipper frontend/public/fonts/ /app/frontend/public/fonts/
COPY --chown=clipper:clipper examples/ /app/examples/
COPY --chown=clipper:clipper .env.example /app/.env.example
USER 10001:10001
ENV MEDIA_ROOT=/data/media FFMPEG_BIN=ffmpeg FFPROBE_BIN=ffprobe \
    CHINESE_FONT_PATH=/app/frontend/public/fonts/NotoSansCJKsc-Regular.otf
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
