FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Hash-checked wheels only (audit M11): every locked package ships a
# manylinux wheel for Python 3.12 (psycopg2-binary bundles libpq), so no
# compiler or build step - and nothing unpinned - enters the image.
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt

COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
