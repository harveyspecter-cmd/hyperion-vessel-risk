# HYPERION demo image. Needs the outputs/ folder from a real run (python run_all.py).
# docker build -t hyperion . && docker run -p 8501:8501 -p 8000:8000 -e GFW_API_TOKEN=... hyperion
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8501 8000
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port 8000 & streamlit run app/demo.py --server.port 8501 --server.address 0.0.0.0"]
