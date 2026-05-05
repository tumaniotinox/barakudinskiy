FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .

# Создаём директории, если их нет (они в .gitignore)
RUN mkdir -p data sessions

# Healthcheck — есть ли живой питон
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import os; os._exit(0)"

CMD ["python", "main.py"]
