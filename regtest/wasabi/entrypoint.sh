#!/bin/sh
# Usage: entrypoint.sh coordinator | daemon <rpc port>
set -eu
case "$1" in
coordinator)
    dir=/data/coordinator
    mkdir -p "$dir"
    [ -f "$dir/Config.json" ] || cp /opt/wasabi/coordinator.json "$dir/Config.json"
    cd /opt/wasabi/coordinator
    exec dotnet WalletWasabi.Coordinator.dll --datadir="$dir"
    ;;
daemon)
    port="$2"
    cd /opt/wasabi/daemon
    exec dotnet WalletWasabi.Daemon.dll \
        --datadir=/data/client \
        --loglevel="${WASABI_LOGLEVEL:-info}" \
        --network=regtest \
        --usetor=false \
        --jsonrpcserverenabled=true \
        --jsonrpcuser=tgc --jsonrpcpassword=tgc \
        --jsonrpcserverprefixes="http://+:$port/" \
        --bitcoinrpcuri=http://127.0.0.1:18443 \
        --bitcoinrpccredentialstring=tgc:tgc \
        --coordinatoruri=http://127.0.0.1:37126/ \
        --feerateestimationprovider=None \
        --exchangerateprovider=None \
        --downloadnewversion=false \
        --enablegpu=false \
        --maxcoinjoinminingfeerate=1000
    ;;
*)
    echo "unknown role: $1" >&2
    exit 2
    ;;
esac
