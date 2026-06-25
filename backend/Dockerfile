# Dockerfile — packages the FastAPI + ML backend for Google Cloud Run.
# Cloud Run runs containers, so this image contains Python, all the ML
# libraries (TensorFlow/DeepFace/EasyOCR), and the app code.

FROM python:3.11-slim

# System libraries that OpenCV / EasyOCR / DeepFace need at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first (better layer caching).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code.
COPY . .

# Pre-download the ML models at build time so the first real request isn't
# slow (and so a fresh Cloud Run instance is ready immediately).
# This runs the same model-loading paths the app uses.
RUN python - <<'PY'
try:
    import easyocr
    easyocr.Reader(["en", "ms"], gpu=False)
    print("EasyOCR models cached")
except Exception as e:
    print("EasyOCR prefetch skipped:", e)
try:
    from deepface import DeepFace
    DeepFace.build_model("Facenet")
    print("DeepFace Facenet cached")
except Exception as e:
    print("DeepFace prefetch skipped:", e)
PY

# Cloud Run provides the port via the PORT env var (defaults to 8080).
ENV PORT=8080
EXPOSE 8080

# Start the API. Use the shell form so $PORT expands.
CMD uvicorn main:app --host 0.0.0.0 --port ${PORT}
