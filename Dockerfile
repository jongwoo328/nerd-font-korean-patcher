FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM nerdfonts/patcher:4.22.1

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/patcher-env \
    UV_PYTHON_DOWNLOADS=never \
    NERD_FONTS_PATCHER=/nerd/font-patcher

COPY --from=uv /uv /usr/local/bin/uv
COPY LICENSE pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-cache \
    && fontforge --script "$NERD_FONTS_PATCHER" --version
COPY patch.py ./

ENTRYPOINT ["/opt/patcher-env/bin/python", "/app/patch.py"]
CMD ["--help"]
