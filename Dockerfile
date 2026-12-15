FROM julia:1.13.4-bookworm AS math-validation-build
WORKDIR /workspace/math-validation
COPY math-validation/ ./
RUN julia --startup-file=no --project=@stdlib test/runtests.jl \
    && touch /julia-math-validation.ok

FROM gcc:14.4.0-trixie AS cpp-signal-build
WORKDIR /workspace/cpp/trion-signal-processing
COPY cpp/trion-signal-processing/ ./
RUN g++ -std=c++20 -Wall -Wextra -Wpedantic -Werror -O2 \
      -Iinclude src/spectral.cpp tests/spectral_tests.cpp -o /cpp-spectral-tests \
    && /cpp-spectral-tests \
    && g++ -std=c++20 -Wall -Wextra -Wpedantic -Werror -O2 -fPIC -shared \
      -static-libgcc -static-libstdc++ -Iinclude src/spectral.cpp src/c_api.cpp \
      -o /trion_signal_processing.so \
    && touch /cpp-signal-validation.ok

FROM golang:1.26.1-alpine AS gateway-build
WORKDIR /src/gateway
COPY gateway/go.mod ./
COPY gateway/*.go ./
RUN go test ./... \
    && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /witness-world-gateway .

FROM rust:1.100.1-bookworm AS rust-core-build
WORKDIR /core
COPY rust/trion-core/Cargo.toml rust/trion-core/Cargo.lock ./
COPY rust/trion-core/src ./src
RUN rustup target add wasm32-unknown-unknown \
    && cargo test --locked \
    && cargo build --locked --release \
    && cargo build --locked --target wasm32-unknown-unknown --release

FROM node:22-alpine AS frontend-build
WORKDIR /workspace/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY sdk/typescript/ /workspace/sdk/typescript/
COPY --from=rust-core-build /core/target/wasm32-unknown-unknown/release/trion_core.wasm /workspace/rust/trion-core/target/wasm32-unknown-unknown/release/trion_core.wasm
RUN npm run typecheck \
    && node --experimental-strip-types ../sdk/typescript/runtime-tests/client.test.mjs \
    && node build.mjs
COPY --from=rust-core-build /core/target/wasm32-unknown-unknown/release/trion_core.wasm /workspace/frontend/dist/assets/trion_core.wasm

FROM python:3.13-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TRION_SEED_DEMO_DATA=false
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && mkdir -p /app/lib \
    && groupadd --system app \
    && useradd --system --gid app --home-dir /app app
COPY backend/ ./backend/
COPY --from=rust-core-build /core/target/release/libtrion_core.so /app/lib/libtrion_core.so
COPY --from=cpp-signal-build /trion_signal_processing.so /app/lib/trion_signal_processing.so
COPY scripts/bootstrap_timescale.py scripts/container_entrypoint.py ./scripts/
COPY --from=gateway-build /witness-world-gateway /app/bin/witness-world-gateway
COPY --from=math-validation-build /julia-math-validation.ok /app/build-metadata/julia-math-validation.ok
COPY --from=cpp-signal-build /cpp-signal-validation.ok /app/build-metadata/cpp-signal-validation.ok
COPY --from=frontend-build /workspace/frontend/dist ./frontend/dist
RUN mkdir -p /app/data/media && chown -R app:app /app/data
USER app:app
ENTRYPOINT ["python", "/app/scripts/container_entrypoint.py"]
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1
