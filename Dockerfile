FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
ENV PORT=8090
ENV USE_LOCAL_DB=false
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8080

CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}

