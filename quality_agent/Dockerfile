FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
COPY quality_agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY quality_agent/*.py quality_agent/index.html quality_agent/
COPY docs/domain.md docs/modeling.md docs/column_dictionary.csv docs/
COPY data/README.md data/
USER 10001
CMD ["uvicorn", "quality_agent.api:app", "--host", "0.0.0.0", "--port", "8081"]
