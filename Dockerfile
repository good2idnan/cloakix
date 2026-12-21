# syntax=docker/dockerfile:1
# Cloakix REST API with Arabic + English NER models baked in (runs offline).
#   docker build -t cloakix .
#   docker run -p 127.0.0.1:8000:8000 -e CLOAKIX_API_KEY cloakix
# Set CLOAKIX_API_KEY first. The server refuses 0.0.0.0 without a key.
FROM python:3.12-slim-trixie AS build

# Apply available base-image fixes without shipping the apt package lists.
RUN --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update -o APT::Update::Error-Mode=any \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends

# Keep Debian metadata and copyright notices with the three additional CPython
# runtime libraries. The final image can still be audited without dpkg or apt.
RUN set -eu; \
    mkdir -p /runtime/var/lib/dpkg/status.d; \
    for package in libbz2-1.0 libffi8 liblzma5; do \
        dpkg-query -s "$package" > "/runtime/var/lib/dpkg/status.d/$package"; \
        dpkg-query -L "$package" | grep -E '^/usr/lib/.*\.so(\.|$)' > /tmp/libs; \
        xargs -a /tmp/libs cp -a --parents -t /runtime; \
        cp --parents "/usr/share/doc/$package/copyright" /runtime; \
    done

ENV PIP_NO_CACHE_DIR=1 HF_HOME=/opt/hf-cache

# Match the NER extra's upper bound without disabling weights-only loading.
RUN pip install --upgrade pip setuptools "filelock>=4.3" \
 && pip install "torch>=2.6,<2.16" --index-url https://download.pytorch.org/whl/cpu

WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
# The image redistributes the NER models, so their license texts ship with it.
COPY licenses ./licenses
COPY src ./src

RUN pip install ".[api,ner]" && pip check
RUN cloakix download-models \
 && python -m pip uninstall -y pip \
 && mkdir -p /runtime/usr/local/bin \
 && ln -s python3.12 /runtime/usr/local/bin/python3 \
 && ln -s python3.12 /runtime/usr/local/bin/python

# Only serve the text API. The optional SQLite vault uses a full Python install.
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:147226966a55b5d45e282d5c504872f2b0abcc2ef2a3a7eba44f8e175f872bdd
COPY --from=build /runtime/ /
COPY --from=build /usr/local/bin/python3.12 /usr/local/bin/
COPY --from=build /usr/local/bin/cloakix /usr/local/bin/cloakix
COPY --from=build /usr/local/lib/libpython3.12.so.1.0 /usr/local/lib/
# Omit optional DB, terminal and Unix utilities and their native extensions.
# Python's uuid module has a standard pure Python implementation.
COPY --from=build --exclude=ensurepip --exclude=idlelib --exclude=tkinter \
    --exclude=lib-dynload/_sqlite3.* --exclude=lib-dynload/_dbm.* \
    --exclude=lib-dynload/_gdbm.* --exclude=lib-dynload/_curses* \
    --exclude=lib-dynload/_crypt.* --exclude=lib-dynload/_uuid.* \
    --exclude=lib-dynload/readline.* --exclude=lib-dynload/_tkinter.* \
    /usr/local/lib/python3.12/ /usr/local/lib/python3.12/
COPY --from=build /opt/hf-cache /opt/hf-cache
COPY --from=build /app/licenses /app/licenses
COPY --from=build /app/LICENSE /app/NOTICE /app/

ENV PATH=/usr/local/bin:/usr/bin:/bin LD_LIBRARY_PATH=/usr/local/lib \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/hf-cache HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
WORKDIR /app
USER 65532:65532
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

ENTRYPOINT []
CMD ["cloakix", "serve", "--host", "0.0.0.0", "--port", "8000"]
