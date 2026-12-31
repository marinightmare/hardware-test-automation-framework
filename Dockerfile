FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY hwtest ./hwtest
COPY examples ./examples
RUN python -m pip install --no-cache-dir .
USER 65534:65534
ENTRYPOINT ["hwtest"]
