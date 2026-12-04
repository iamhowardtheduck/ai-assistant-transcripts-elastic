FROM python:3.12-slim
RUN pip install --no-cache-dir torch==2.8.0 --index-url https://download.pytorch.org/whl/cu128 \
 && pip install --no-cache-dir transformers==4.57.1 sentencepiece==0.2.0 protobuf==5.29.5 \
      fastapi==0.115.12 uvicorn==0.34.3
WORKDIR /app
COPY server.py groups.json models.json /app/
ENV HF_HOME=/hf NLI_GROUPS=/app/groups.json NLI_MODELS=/app/models.json
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8099", "--workers", "1"]
