# Multi-stage build for gateway-visa (C++17 / CMake / Asio / Boost / OpenSSL / libpqxx)
FROM ubuntu:24.04 AS builder

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    ninja-build \
    git \
    ca-certificates \
    libssl-dev \
    libboost-dev \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY CMakeLists.txt ./
COPY src ./src
COPY test ./test

RUN cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
    && cmake --build build --target gateway_visa -j"$(nproc)"

FROM ubuntu:24.04 AS runtime

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    libssl3 \
    libpq5 \
    gettext-base \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /src/build/gateway_visa /app/gateway_visa
# config.json é gerado na subida (docker/entrypoint.sh) a partir de DB_HOST, DB_NAME, DB_USER, DB_PASSWORD...
COPY docker/config.template.json /app/config.template.json
COPY docker/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh
COPY routes.json /app/routes.json

EXPOSE 8889

ENTRYPOINT ["/app/entrypoint.sh"]
