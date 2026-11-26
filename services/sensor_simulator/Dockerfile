FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /svc
RUN pip install fastapi==0.115.5 uvicorn==0.32.1
COPY app.py .
CMD ["python", "app.py"]
