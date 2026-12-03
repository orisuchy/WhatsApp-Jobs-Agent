FROM python:3.11-slim

# llmfit (Manual hardware mode in the model chooser): pinned, checksum verified, musl build chosen by architecture
ARG LLMFIT_VERSION=1.1.22
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && case "${TARGETARCH:-$(dpkg --print-architecture)}" in arm64) A=aarch64;; amd64) A=x86_64;; *) echo "unsupported arch" >&2; exit 1;; esac \
    && N="llmfit-v${LLMFIT_VERSION}-${A}-unknown-linux-musl" \
    && U="https://github.com/AlexsJones/llmfit/releases/download/v${LLMFIT_VERSION}/${N}.tar.gz" \
    && curl -fsSL -o /tmp/l.tgz "$U" && curl -fsSL -o /tmp/l.sha256 "$U.sha256" \
    && echo "$(cut -d' ' -f1 /tmp/l.sha256)  /tmp/l.tgz" | sha256sum -c - \
    && tar -xzf /tmp/l.tgz -C /tmp && install -m 755 "/tmp/${N}/llmfit" /usr/local/bin/llmfit \
    && rm -rf /tmp/l.* "/tmp/${N}" /var/lib/apt/lists/* && apt-get purge -y curl && apt-get autoremove -y

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
