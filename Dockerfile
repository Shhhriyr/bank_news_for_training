FROM python:3.9-slim

# Set working directory
WORKDIR /app

# Install system dependencies (optional, but good for some python packages)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the scraper code
COPY scraper.py .

# Run the scraper
CMD ["python", "scraper.py"]
