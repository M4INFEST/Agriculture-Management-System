FROM python:3.10-slim
WORKDIR /app

# Install OS-level build + ML dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

# Copy and install Python dependencies first (layer caching)
COPY cloud_node/requirements.txt /app/cloud_node/requirements.txt
RUN pip install --no-cache-dir -r /app/cloud_node/requirements.txt

# Copy full project source
COPY . /app/

ENV REDIS_URL="redis://redis_broker:6379/0"
ENV PYTHONPATH="/app"

EXPOSE 8001
CMD ["uvicorn", "cloud_node.main:app", "--host", "0.0.0.0", "--port", "8001"]
