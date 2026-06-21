# lekki obraz pythona
FROM python:3.12-slim

WORKDIR /srv

# wersja aplikacji wbudowana w obraz (v1 vs v2 - do aktualizacji kroczacej)
ARG APP_VERSION=1.0
ENV APP_VERSION=${APP_VERSION}
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .

EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
