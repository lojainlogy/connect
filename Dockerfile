FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
ENV MEDIMAGING_DATA=/data
ENV MEDIMAGING_HTTPS=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

RUN useradd -m app && mkdir -p /data && chown -R app /data /app

USER app

EXPOSE 8000

CMD ["python", "run.py"]
