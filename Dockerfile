FROM node:24-slim AS web
WORKDIR /app/web
COPY web/package*.json ./
RUN npm ci
COPY web ./
COPY src/claimcv/locales ../src/claimcv/locales
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY --from=web /app/src/claimcv/static ./src/claimcv/static
RUN pip install --no-cache-dir . && useradd --create-home app
USER app
ENV CLAIMCV_HOME=/home/app/data
VOLUME /home/app/data
EXPOSE 8755
# ClaimCV has no login. Publish the port on localhost only: -p 127.0.0.1:8755:8755
CMD ["claimcv", "serve", "--host", "0.0.0.0", "--allow-network", "--no-browser"]
