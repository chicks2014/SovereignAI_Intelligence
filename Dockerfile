FROM python:3.11-slim

WORKDIR /app

# System deps needed by unstructured, presidio, sentence-transformers
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    git \
    libmagic1 \
    poppler-utils \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

# Install Python deps first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Download spaCy model required by Presidio
RUN python -m spacy download en_core_web_lg

# Copy source
COPY src/ ./src/
COPY pyproject.toml .

# Install the package itself (no deps, already installed above)
RUN pip install --no-cache-dir --upgrade setuptools wheel && \
    pip install --no-cache-dir --no-deps -e .

# Create logs directory
RUN mkdir -p logs

EXPOSE 8001

CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8001"]
