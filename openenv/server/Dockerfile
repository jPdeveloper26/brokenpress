# BrokenPress on OpenEnv: one container runs WordPress (7.1 on SQLite, as in WP-Bench's runtime)
# and the OpenEnv server that breaks, resets and scores it.

ARG BASE_IMAGE=ghcr.io/openenv/openenv-base:latest

# --- Python dependencies, installed with uv as in OpenEnv's template --------------------------
FROM ${BASE_IMAGE} AS builder
WORKDIR /app/env
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY . /app/env
RUN if ! command -v uv >/dev/null 2>&1; then \
        curl -LsSf https://astral.sh/uv/install.sh | sh && \
        mv /root/.local/bin/uv /usr/local/bin/uv && mv /root/.local/bin/uvx /usr/local/bin/uvx; \
    fi
RUN --mount=type=cache,target=/root/.cache/uv uv sync --no-editable && mv /app/env/.venv /app/.venv

# --- Runtime: WordPress plus the server -------------------------------------------------------
FROM ${BASE_IMAGE}

USER root

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        php-cli php-sqlite3 php-curl php-xml php-mbstring php-zip php-gd \
        unzip curl git ca-certificates && \
    rm -rf /var/lib/apt/lists/*

ARG WP_CLI_VERSION=2.12.0
ARG WORDPRESS_VERSION=7.1
ARG SQLITE_INTEGRATION_VERSION=3.0.2
ARG SQLITE_INTEGRATION_SHA256=a7c506b95283e90544aa9dcf0096cb5a5eea4afd7d690ae350940a50654c8bfd

# The image is built read-only friendly: the pristine site and its snapshot live under /opt, and
# the server copies the site to /tmp/site at startup, because sandboxes (and the OpenEnv
# validator) run containers as an unprivileged user with only /tmp writable.
ENV WP_CLI_ALLOW_ROOT=1 \
    BROKENPRESS_PRISTINE=/opt/wordpress \
    BROKENPRESS_ROOT=/tmp/site \
    BROKENPRESS_SNAPSHOT=/opt/brokenpress-clean \
    HOME=/tmp \
    WP_CLI_CACHE_DIR=/tmp/.wp-cli/cache

RUN curl -fsSL "https://github.com/wp-cli/wp-cli/releases/download/v${WP_CLI_VERSION}/wp-cli-${WP_CLI_VERSION}.phar" \
        -o /usr/local/bin/wp && \
    chmod +x /usr/local/bin/wp

WORKDIR /opt/wordpress

RUN php -d memory_limit=512M /usr/local/bin/wp core download --version=${WORDPRESS_VERSION} --path=/opt/wordpress

# The official MySQL-to-SQLite drop-in, pinned by checksum, so no database server is needed.
RUN curl -fsSL "https://github.com/WordPress/sqlite-database-integration/releases/download/v${SQLITE_INTEGRATION_VERSION}/plugin-sqlite-database-integration.zip" \
        -o /tmp/sqlite.zip && \
    echo "${SQLITE_INTEGRATION_SHA256}  /tmp/sqlite.zip" | sha256sum -c - && \
    unzip -q /tmp/sqlite.zip -d /tmp/sqlite && \
    mv /tmp/sqlite/plugin-sqlite-database-integration wp-content/plugins/sqlite-database-integration && \
    cp wp-content/plugins/sqlite-database-integration/db.copy wp-content/db.php && \
    rm -rf /tmp/sqlite /tmp/sqlite.zip

# Nothing listens on localhost:8888, so WordPress's loopback and cron requests fail the same way
# on every run, which keeps episodes deterministic.
RUN wp config create --dbname=wordpress --dbuser=wordpress --dbpass=wordpress --skip-check && \
    wp core install --url=http://localhost:8888 --title="BrokenPress" --admin_user=admin \
        --admin_password="$(head -c 24 /dev/urandom | base64)" --admin_email=admin@example.test --skip-email

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/env /app/env
RUN ln -s /app/.venv /app/env/.venv
ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app/env

# Record the clean site that every reset returns to, and let any user read it.
RUN brokenpress --backend local --root /opt/wordpress --snapshot /opt/brokenpress-clean snapshot && \
    chmod -R a+rX /opt/wordpress /opt/brokenpress-clean

ENV PYTHONPATH="/app/env"

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["sh", "-c", "cd /app/env && exec uvicorn server.app:app --host 0.0.0.0 --port 8000"]
