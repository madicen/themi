# Themi: one container running the Telegram bot, scheduler and website.
# The base can come from elsewhere when Docker Hub refuses (tools/smoke_container.sh).
ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_TIMEOUT=60 \
    PIP_RETRIES=10
# (A slow PyPI: pip waits 60 s, not 15, and tries 10 times, not 5, before failing the build.)

WORKDIR /app
COPY pyproject.toml ./
# The dependencies first, from pyproject.toml alone, so a change to the code reuses this
# layer (the slowest step by far for the Pi's arm64 image, built under emulation). With
# them the optional connectors: OurGroceries, ThinQ's pushes, the Roborock vacuum, the
# oven (SmartHQ), Google Keep (groceries said to Google Home), and the reading voice's engine. A module whose extra is left
# out shows "Not in this install" on the Modules page.
ARG EXTRAS="ourgroceries thinq roborock smarthq keep story_voice"
RUN python -c "import sys, tomllib; p = tomllib.load(open('pyproject.toml', 'rb'))['project']; \
print('\n'.join(p['dependencies'] + [d for e in sys.argv[1:] for d in p['optional-dependencies'][e]]))" \
        $EXTRAS > /tmp/requirements.txt \
    && pip install -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt
COPY README.md ./
COPY src ./src
RUN pip install --no-deps .
# The Android app (AP3), when the release built one: themi.apk and themi.apk.version, beside
# this file. The pattern lets an image without them build too, and /app is then not there.
COPY README.md themi.ap[k]* ./android/
ENV THEMI_APP_FILE=/app/android/themi.apk

# Which release this is (the tag, from the release workflow); `themi --version` says it.
# After the installs, since it changes every release and would otherwise rebuild them.
ARG THEMI_BUILD_VERSION=dev
ENV THEMI_BUILD_VERSION=$THEMI_BUILD_VERSION

# Run as an unprivileged user; the database lives on the /data volume.
RUN useradd --create-home --uid 10001 themi \
    && mkdir -p /data \
    && chown themi:themi /data
USER themi

ENV THEMI_DB_PATH=/data/themi.db \
    THEMI_HTTP_HOST=0.0.0.0 \
    THEMI_HTTP_PORT=8080
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4).status == 200 else 1)"

ENTRYPOINT ["themi"]
CMD ["run"]
