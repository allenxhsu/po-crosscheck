FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && useradd -m app && mkdir /data && chown app /data
USER app
ENV PO_CROSSCHECK_HOME=/data
EXPOSE 8765
CMD ["po-crosscheck", "ui", "--no-browser", "--host", "0.0.0.0", "--port", "8765"]
