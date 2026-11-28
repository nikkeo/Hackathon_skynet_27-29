FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv==0.10.12
COPY pyproject.toml uv.lock ./
COPY src ./src
COPY dashboard ./dashboard
COPY data/evaluation ./data/evaluation
COPY config ./config
COPY data/demo/demo_offer.json ./data/demo/demo_offer.json
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"
ENTRYPOINT ["uv", "run", "--no-sync", "skynet"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
