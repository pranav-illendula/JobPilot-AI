FROM python:3.14-slim

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY templates ./templates
COPY pyproject.toml ./pyproject.toml
RUN mkdir -p data/uploads data/tailored

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.web:app", "--host", "0.0.0.0", "--port", "8000"]
