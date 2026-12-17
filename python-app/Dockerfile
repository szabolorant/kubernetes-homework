FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    APP_MODE=server

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

USER 1000
EXPOSE 5000

CMD ["python", "app.py"]
