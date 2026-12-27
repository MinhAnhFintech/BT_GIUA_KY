# Backend FastAPI: API + scheduler ETL + AI (PhoBERT, EasyOCR) + xuất PDF (WeasyPrint)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Ho_Chi_Minh \
    # Model tải lần đầu (PhoBERT ~540 MB, EasyOCR ~100 MB) nằm trên volume, không tải lại khi tạo lại container
    HF_HOME=/data/cache/huggingface \
    EASYOCR_MODULE_PATH=/data/cache/easyocr \
    MPLCONFIGDIR=/tmp/matplotlib

# Pango/HarfBuzz cho WeasyPrint; Noto Sans có đủ dấu tiếng Việt cho PDF; glib cho OpenCV (EasyOCR)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-noto-core libglib2.0-0 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# torch / torchvision bản CPU trước (~200 MB thay vì ~2.5 GB bản CUDA), sau đó phần còn lại
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt requirements-vnstock.txt ./
RUN pip install -r requirements.txt
# vnstock là tuỳ chọn (kho 4.x ngừng phục vụ từ 10/11/2026): không cài được thì vẫn chạy bằng dữ liệu mẫu
RUN pip install -r requirements-vnstock.txt \
    || echo "CANH BAO: khong cai duoc vnstock - khong dong bo duoc gia/BCTC moi, dung du lieu mau"

COPY . .
RUN mkdir -p data static/reports logs

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
    CMD curl -fs http://localhost:8000/api/v1/health || exit 1

# 1 worker: nhiều worker = nhiều scheduler chạy trùng job
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
