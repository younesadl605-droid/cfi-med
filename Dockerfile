FROM python:3.12-slim
# OCR (scans / photos sans IA) + lecture des anciens fichiers Word .doc
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra antiword \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "webapp:app", "--host", "0.0.0.0", "--port", "8080"]
