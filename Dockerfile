FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app

# versi dependensi dikunci agar hasil replikasi identik
COPY requirements.lock.txt ./
RUN pip install --no-cache-dir -r requirements.lock.txt

COPY src ./src
COPY sql ./sql
COPY dashboard ./dashboard

CMD ["python", "-m", "eds.pipeline", "all"]
