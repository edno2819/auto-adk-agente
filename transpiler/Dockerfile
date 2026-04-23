FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# gcc + headers cobrem builds de wheels nativos (pydantic-core, etc.) em
# arquiteturas onde a wheel pré-compilada não existe.
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libffi-dev \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Instala deps primeiro para aproveitar o cache de camadas: requirements.txt
# muda com menos frequência do que o código.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Código-fonte + config + docs (exemplos ficam no host e são montados via -v).
COPY transpiler/ ./transpiler/
COPY config/ ./config/
COPY docs/ ./docs/
COPY main.py ./

# Usuário não-root.
RUN useradd --create-home --uid 1000 app \
 && chown -R app:app /app
USER app

# Diretório de trabalho para schemas e outputs montados via volume.
WORKDIR /work
RUN mkdir -p /work/output

ENV PYTHONPATH=/app

ENTRYPOINT ["python", "-m", "transpiler"]
CMD ["--help"]
