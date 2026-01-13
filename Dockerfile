# Use Python 3.11 runtime as base image (matching AWS Lambda runtime)
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy all lambda directories
COPY lambdas/ /app/lambdas/
COPY layers/ /app/layers/

# Install dependencies for each lambda
RUN pip install --no-cache-dir -r /app/lambdas/rekognition/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/processFaces/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/parser/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/poller/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/athenaQuery/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/getStat/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/getImage/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/delImage/requirements.txt || true
RUN pip install --no-cache-dir -r /app/lambdas/glueDatabaseInit/requirements.txt || true

# Install common dependencies
RUN pip install --no-cache-dir \
    boto3 \
    aws-xray-sdk \
    aws-embedded-metrics \
    requests \
    pillow

# Set environment variables (defaults for local testing)
ENV AWS_DEFAULT_REGION=us-east-1
ENV Bucket=test-bucket
ENV BUCKET_NAME=test-bucket
ENV TwitterDeliveryStream=test-stream

# Keep container running for local development
CMD ["tail", "-f", "/dev/null"]
