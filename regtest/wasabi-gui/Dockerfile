# Wasabi desktop GUI from the same pinned release as the stack's daemons
# (regtest/wasabi/Dockerfile), for part 2 of the manual walkthrough. The
# image only carries the build: `make wasabi-gui` exports it to a folder
# outside the repository and `walkthrough.py wasabi-gui` runs it on the host.
FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
ARG WASABI_TAG=v2.8.5
ARG WASABI_COMMIT=86ea7242ca218c1d576db2756bb22dc165cc7325
RUN git clone --depth 1 --branch "$WASABI_TAG" \
        https://github.com/WalletWasabi/WalletWasabi.git /src \
    && test "$(git -C /src rev-parse HEAD)" = "$WASABI_COMMIT"
WORKDIR /src
RUN dotnet publish WalletWasabi.Fluent.Desktop -c Release -r linux-x64 \
        --self-contained -o /out/gui

FROM scratch
COPY --from=build /out/gui /
