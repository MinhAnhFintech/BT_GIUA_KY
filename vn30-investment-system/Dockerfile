# Stage 1: build the React dashboard.
FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI backend that also serves the built dashboard on port 8000.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VNSTOCK_DISABLE_AGENT_SETUP=1 \
    VNSTOCK_AGENT_TARGETS=none
# DejaVuSans is the Linux font the PDF generator embeds for Vietnamese text.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY backend/ backend/
RUN pip install --no-cache-dir . --extra-index-url https://vnstocks.com/api/simple
COPY config/ config/
COPY scripts/ scripts/
COPY --from=frontend /app/frontend/dist frontend/dist
RUN mkdir -p data reports_out
EXPOSE 8000
# Inside the container the API must bind 0.0.0.0; publish it on the host loopback only:
#   docker run -p 127.0.0.1:8000:8000 ...
ENV VN30_BIND_ALL=1
CMD ["python", "-m", "backend.app.api", "--port", "8000"]
