FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EMU5G_ALLOW_PUBLIC_BIND=1 \
    EMU5G_WEB_HOST=0.0.0.0 \
    PORT=8080

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY emu5g ./emu5g
COPY data ./data
COPY radio_config.yaml .

EXPOSE 8080

CMD ["sh", "-c", "python -m emu5g.web --host 0.0.0.0 --port ${PORT:-8080} --allow-public-bind --no-live-nodes"]
