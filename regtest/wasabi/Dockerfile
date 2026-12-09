# Wasabi coordinator and daemon built from a pinned release, regtest only.
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
ARG WASABI_TAG=v2.8.5
ARG WASABI_COMMIT=86ea7242ca218c1d576db2756bb22dc165cc7325
RUN git clone --depth 1 --branch "$WASABI_TAG" \
        https://github.com/WalletWasabi/WalletWasabi.git /src \
    && test "$(git -C /src rev-parse HEAD)" = "$WASABI_COMMIT"
WORKDIR /src
RUN dotnet publish WalletWasabi.Coordinator -c Release -o /out/coordinator \
    && dotnet publish WalletWasabi.Daemon -c Release -o /out/daemon

FROM mcr.microsoft.com/dotnet/aspnet:10.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /out /opt/wasabi
COPY coordinator.json /opt/wasabi/coordinator.json
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
