FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home planner
COPY alembic.ini .
COPY migrations migrations
COPY app app
RUN mkdir exports && chown planner exports
USER planner
EXPOSE 8000
CMD ["sh", "-c", "python -m app.initialize && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
