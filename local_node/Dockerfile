FROM python:3.10-slim
WORKDIR /app

# Install OS-level dependencies for OpenCV + edge AI
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

# Copy and install Python dependencies first (layer caching)
COPY local_node/requirements.txt /app/local_node/requirements.txt
RUN pip install --no-cache-dir -r /app/local_node/requirements.txt

# Copy full project source
COPY . /app/

ENV REDIS_URL="redis://redis_broker:6379/0"
ENV CLOUD_API_URL="http://cloud_api:8001"
ENV PYTHONPATH="/app"

EXPOSE 8000
CMD ["uvicorn", "local_node.main:app", "--host", "0.0.0.0", "--port", "8000"]
