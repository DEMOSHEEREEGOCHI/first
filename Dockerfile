FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin appuser
COPY config.py main.py ./
COPY bot/ ./bot/
COPY services/ ./services/
COPY storage/ ./storage/
RUN chown -R appuser:appuser /app
USER appuser

EXPOSE 9101
CMD ["python", "main.py"]
