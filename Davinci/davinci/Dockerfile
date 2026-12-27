FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml ./
COPY requirements.lock ./
COPY src ./src
RUN pip install --no-cache-dir -c requirements.lock . && useradd --uid 10001 --create-home davinci \
    && mkdir /app/.davinci && chown davinci /app/.davinci
USER davinci
EXPOSE 8000
CMD ["uvicorn", "davinci.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
