FROM python:3.12-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM api
COPY requirements-community.txt .
RUN pip install --no-cache-dir -r requirements-community.txt
RUN useradd -m -u 10001 aitable && mkdir /srv/data && chown aitable /srv/data
COPY app/ ./app/
COPY community.py .
COPY --from=web /web/dist ./frontend/dist
USER aitable
EXPOSE 8000
CMD ["python", "community.py"]
