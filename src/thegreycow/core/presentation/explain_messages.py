"""The message catalog of ``explain``: one template per key, in Spanish
and English. ``MESSAGES`` joins it with the cut texts of ``explain_cuts``. Same
conventions: ``str.format`` fields, numbers already formatted."""

from __future__ import annotations

from collections.abc import Mapping

from thegreycow.core.presentation.explain_cuts import CUT_MESSAGES

BASE_MESSAGES: dict[str, dict[str, str]] = {
    "remix_cost_warning": {
        "es": (
            "Necesita {rounds} más para madurar en el perfil {profile}: "
            "unos {cost} sats de minería ({pct} % del importe). Puedes bajar de "
            "perfil o gastarla desactivando R3 de forma explícita."
        ),
        "en": (
            "It needs {rounds} more to mature in the {profile} profile: "
            "about {cost} sats in mining fees ({pct} % of the amount). You can "
            "switch to a lower profile or spend it by explicitly disabling R3."
        ),
    },
    "R0": {
        "es": "{coin} viene de un depósito sin etiquetar: etiqueta su origen antes de gastarla.",
        "en": "{coin} comes from an unlabelled deposit: label its origin before spending it.",
    },
    "R0_payee": {
        "es": "{coin} es el cambio de un pago sin declarar ({txids}): di a quién pagaste antes de gastarla.",
        "en": "{coin} is the change of an undeclared payment ({txids}): say whom you paid before spending it.",
    },
    "R1": {
        "es": "Junta monedas de grupos de trazabilidad distintos ({groups}).",
        "en": "It merges coins of different traceability groups ({groups}).",
    },
    "R1_table": {
        "es": (
            "Junta monedas de grupos de trazabilidad distintos ({groups}): tu "
            "tabla de mezclas lo deja con coste. Las monedas sin rastro quedan "
            "atadas a tu rastro bancario para siempre."
        ),
        "en": (
            "It merges coins of different traceability groups ({groups}): your "
            "mixing table allows it at a cost. The untraced coins stay tied to "
            "your bank trail for good."
        ),
    },
    "R1_same_group": {
        "es": "Tu tabla de mezclas no deja juntar orígenes del grupo {group}, y este gasto une {pairs}.",
        "en": "Your mixing table does not allow joining origins of the {group} group, and this spend links {pairs}.",
    },
    "R1_permissive": {
        "es": (
            "Cruza grupos de trazabilidad ({groups}) en modo permisivo: tras la "
            "fusión quedan {anonset} posibles orígenes."
        ),
        "en": (
            "It crosses traceability groups ({groups}) in permissive mode: "
            "{anonset} possible origins remain after the merge."
        ),
    },
    "R2_change": {
        "es": (
            "{linked} es el cambio de la entrada que produjo {mixed}: juntarlas "
            "revela cuál de las {k} salidas es tuya."
        ),
        "en": (
            "{linked} is the change of the input that produced {mixed}: merging "
            "them reveals which of the {k} outputs is yours."
        ),
    },
    "R2_cluster": {
        "es": (
            "{linked} ya está vinculada con la entrada que produjo {mixed}: "
            "juntarlas revela cuál de las {k} salidas es tuya."
        ),
        "en": (
            "{linked} is already linked to the input that produced {mixed}: "
            "merging them reveals which of the {k} outputs is yours."
        ),
    },
    "R3": {
        "es": "{coin} aún no ha madurado: tiene {anonset} posibles orígenes (mínimo {a_min}) y {hops} (mínimo {min_hops}).{left}",
        "en": "{coin} has not matured yet: it has {anonset} possible origins (minimum {a_min}) and {hops} (minimum {min_hops}).{left}",
    },
    "R3_anonset": {
        "es": "{coin} aún no ha madurado: tiene {anonset} posibles orígenes (mínimo {a_min}).{left}",
        "en": "{coin} has not matured yet: it has {anonset} possible origins (minimum {a_min}).{left}",
    },
    "R3_hops": {
        "es": "{coin} aún no ha madurado: lleva {hops} (mínimo {min_hops}).{left}",
        "en": "{coin} has not matured yet: it has {hops} (minimum {min_hops}).{left}",
    },
    "R3_left_one": {"es": " Le falta 1 ronda.", "en": " It needs 1 more round."},
    "R3_left": {
        "es": " Le faltan unas {rounds} rondas.",
        "en": " It needs about {rounds} more rounds.",
    },
    "suggest_h1": {
        "es": "{coin} viene de la misma transacción que {other}, que etiquetaste como {tag}.",
        "en": "{coin} comes from the same transaction as {other}, which you labelled {tag}.",
    },
    "suggest_h2_kyc": {
        "es": 'La etiqueta "{text}" nombra a {provider}, un exchange con KYC.',
        "en": 'The label "{text}" names {provider}, an exchange with KYC.',
    },
    "suggest_h2_p2p": {
        "es": 'La etiqueta "{text}" nombra a {provider}, un intercambio P2P: si pagaste por banco es P2P-trace; si fue en efectivo cara a cara, elige F2F-known o F2F-anon.',
        "en": 'The label "{text}" names {provider}, a P2P exchange: if you paid through a bank it is P2P-trace; if it was cash face to face, choose F2F-known or F2F-anon.',
    },
    "cli_tag_or_accept": {
        "es": "Indica la clase o --accept, no las dos, y siempre con un depósito o moneda.",
        "en": "Give the class or --accept, not both, and always with a deposit or coin.",
    },
    "cli_suggestion": {
        "es": "  {n}. {tag} ({heuristic}): {reason}",
        "en": "  {n}. {tag} ({heuristic}): {reason}",
    },
    "cli_suggestions_for": {
        "es": "Sugerencias para {coin}:",
        "en": "Suggestions for {coin}:",
    },
    "cli_no_suggestions": {
        "es": "No hay sugerencias para {ref}: etiquétala con tgc label <dir> {ref} <CLASE[:proveedor]>.",
        "en": "No suggestions for {ref}: label it with tgc label <dir> {ref} <CLASS[:provider]>.",
    },
    "cli_no_suggestions_all": {
        "es": "No hay sugerencias para ningún depósito sin etiquetar.",
        "en": "No suggestions for any unlabelled deposit.",
    },
    "cli_bad_suggestion": {
        "es": "{ref} no tiene la sugerencia {n} (tiene {count}).",
        "en": "{ref} has no suggestion {n} (it has {count}).",
    },
    "cli_suggestions_hint": {
        "es": "Hay sugerencias para {n} de ellos: tgc label {dir} para verlas.",
        "en": "There are suggestions for {n} of them: tgc label {dir} to see them.",
    },
    "rounds_one": {"es": "1 ronda", "en": "1 round"},
    "rounds_many": {"es": "{n} rondas", "en": "{n} rounds"},
    "blocks_one": {"es": "1 bloque", "en": "1 block"},
    "blocks_many": {"es": "{n} bloques", "en": "{n} blocks"},
    "coins_one": {"es": "1 moneda", "en": "1 coin"},
    "coins_many": {"es": "{n} monedas", "en": "{n} coins"},
    "R4": {
        "es": (
            "{coins} salieron de la misma ronda: el observador sabe que son "
            "de la misma persona. Remezclarlas por separado no lo arregla; "
            "gástalas en pagos distintos."
        ),
        "en": (
            "{coins} came out of the same round: the observer knows they "
            "belong to the same person. Remixing them separately does not fix "
            "it; spend them in separate payments."
        ),
    },
    "R4_with_R8": {
        "es": (
            "{coins} salieron de la misma ronda: el observador sabe que son "
            "de la misma persona. Remezclarlas por separado no lo arregla."
        ),
        "en": (
            "{coins} came out of the same round: the observer knows they "
            "belong to the same person. Remixing them separately does not fix "
            "it."
        ),
    },
    "R4_via": {
        "es": " {coin} volvió de un roundtrip débil y cuenta como {sent}, que salió de esa ronda.",
        "en": " {coin} came back from a weak roundtrip and counts as {sent}, which came out of that round.",
    },
    "R4_via_many": {
        "es": " {coin} volvieron de roundtrips débiles y cuentan como {sent}, que salieron de esa ronda.",
        "en": " {coin} came back from weak roundtrips and count as {sent}, which came out of that round.",
    },
    "R5": {
        "es": "Une por primera vez tus monedas de {pairs}.",
        "en": "It links your coins from {pairs} for the first time.",
    },
    "R5_free": {
        "es": (
            "Une tus monedas de {pairs}. Tu tabla de mezclas lo deja libre, "
            "pero si uno de esos orígenes habla, las monedas quedan unidas."
        ),
        "en": (
            "It links your coins from {pairs}. Your mixing table makes it free, "
            "but if one of those origins talks, the coins are linked."
        ),
    },
    "R5_free_cross": {
        "es": (
            "Une tus monedas de {pairs}. Tu tabla de mezclas lo deja libre, "
            "pero {coins} {tied} a tu rastro bancario para siempre, y también "
            "el cambio, si lo hay."
        ),
        "en": (
            "It links your coins from {pairs}. Your mixing table makes it free, "
            "but {coins} {tied} to your bank trail for good, and so does the "
            "change, if there is one."
        ),
    },
    "R5_tied_one": {"es": "queda atada", "en": "stays tied"},
    "R5_tied_many": {"es": "quedan atadas", "en": "stay tied"},
    "R5_coin": {"es": "{coin} ({amount} sats)", "en": "{coin} ({amount} sats)"},
    "R5_origins": {
        "es": "{n} orígenes: {names}",
        "en": "{n} origins: {names}",
    },
    "R5_same": {
        "es": "{name} (dos depósitos distintos)",
        "en": "{name} (two separate deposits)",
    },
    "R5_same_many": {
        "es": "{name} ({n} depósitos distintos)",
        "en": "{name} ({n} separate deposits)",
    },
    "R6": {
        "es": "La dirección {address} ya aparece en tu historial: reutilizarla vincula este pago con el anterior.",
        "en": "The address {address} is already in your history: reusing it links this payment to the previous one.",
    },
    "R7_alone": {
        "es": "{coin} es el cambio de un pago: el comercio al que pagaste ya sabe que es tuya.",
        "en": "{coin} is the change of a payment: the merchant you paid already knows it is yours.",
    },
    "R7_merge": {
        "es": (
            "{coin} es el cambio de un pago: el comercio al que pagaste sabrá que "
            "esta otra moneda también es tuya."
        ),
        "en": (
            "{coin} is the change of a payment: the merchant you paid will know "
            "that the other coin is yours too."
        ),
    },
    "R8": {
        "es": (
            "{coins} vienen de la misma moneda{origin}: juntarlas anula sus "
            "{rounds} rondas, y remezclar más no lo arregla. Gástalas en pagos "
            "distintos."
        ),
        "en": (
            "{coins} come from the same coin{origin}: merging them cancels "
            "their {rounds} rounds, and remixing more does not fix it. Spend "
            "them in separate payments."
        ),
    },
    "R8_origin": {"es": " de {name}", "en": " from {name}"},
    "R9": {
        "es": "{coin} salió de su última ronda hace {elapsed} (enfriamiento de {cooldown}).",
        "en": "{coin} left its last round {elapsed} ago (cooldown of {cooldown}).",
    },
    "cost_reduce": {
        "es": "Reduce tus posibles orígenes de {before} a {after}.",
        "en": "It reduces your possible origins from {before} to {after}.",
    },
    "cost_cancel": {
        "es": "Anula la mezcla de tu moneda de {name}: pasa de {before} posibles orígenes a 1.",
        "en": "It cancels the mixing of your coin from {name}: from {before} possible origins to 1.",
    },
    "cj_R0": {
        "es": "Excluye {coin} de la próxima ronda hasta etiquetar su origen.",
        "en": "Exclude {coin} from the next round until its origin is labelled.",
    },
    "cj_R0_payee": {
        "es": "Excluye {coin} de la próxima ronda hasta declarar a quién pagaste ({txids}).",
        "en": "Exclude {coin} from the next round until you say whom you paid ({txids}).",
    },
    "cj_R1_same_group": {
        "es": "Tu tabla de mezclas no deja juntar orígenes del grupo {group}, y registrar estas monedas en la misma ronda une {pairs}.",
        "en": "Your mixing table does not allow joining origins of the {group} group, and registering these coins in the same round links {pairs}.",
    },
    "cj_R1": {
        "es": "No registres estas monedas en la misma ronda: son de grupos de trazabilidad distintos ({groups}).",
        "en": "Do not register these coins in the same round: they belong to different traceability groups ({groups}).",
    },
    "cj_R2": {
        "es": "No registres {mixed} y {linked} en la misma ronda: {linked} deshace la mezcla de {mixed}.",
        "en": "Do not register {mixed} and {linked} in the same round: {linked} undoes the mixing of {mixed}.",
    },
    # Command line
    "cli_verdict": {"es": "Veredicto: {verdict}", "en": "Verdict: {verdict}"},
    "cli_cost": {
        "es": "Coste: {bits} bits ({sats} sats). Cadena {chain}, destinatario {recipient}.",
        "en": "Cost: {bits} bits ({sats} sats). Chain {chain}, recipient {recipient}.",
    },
    "cli_coin": {"es": "Moneda {coin}", "en": "Coin {coin}"},
    "cli_founders": {"es": "Fundadores: {names}", "en": "Founders: {names}"},
    "cli_no_founders": {
        "es": "Fundadores: sin etiquetar",
        "en": "Founders: unlabelled",
    },
    "cli_group": {"es": "Grupo: {group}", "en": "Group: {group}"},
    "cli_anonset": {
        "es": "Posibles orígenes: cadena {chain}, destinatario {recipient}",
        "en": "Possible origins: chain {chain}, recipient {recipient}",
    },
    "cli_hops": {"es": "Saltos ciegos: {hops}", "en": "Blind hops: {hops}"},
    "cli_toxic": {
        "es": "Cambio tóxico de coinjoin: no la juntes con lo que salió de esa ronda.",
        "en": "Toxic coinjoin change: do not merge it with what came out of that round.",
    },
    "cli_left": {
        "es": "Necesita {rounds} más para madurar.",
        "en": "It needs {rounds} more to mature.",
    },
    "cli_mature": {
        "es": "Madura en el perfil {profile}.",
        "en": "Mature in the {profile} profile.",
    },
    "cli_assigned": {
        "es": "{coin}: {cls}{provider} (fundador {founder})",
        "en": "{coin}: {cls}{provider} (founder {founder})",
    },
    "desc_unknown_network": {
        "es": "Red desconocida {network!r}.",
        "en": "unknown network {network!r}",
    },
    "desc_private": {
        "es": "El descriptor tiene una clave privada: usa el público.",
        "en": "the descriptor has a private key: use the public one",
    },
    "desc_test_keys": {
        "es": "El descriptor tiene claves de una red de prueba (tpub): elige "
        "testnet, testnet4, signet o regtest.",
        "en": "the descriptor has keys of a test network (tpub): choose testnet, "
        "testnet4, signet or regtest",
    },
    "desc_main_keys": {
        "es": "El descriptor tiene claves de mainnet (xpub), no de {network}: "
        "elige bitcoin.",
        "en": "the descriptor has mainnet keys (xpub), not {network} ones: "
        "choose bitcoin",
    },
    "desc_invalid": {
        "es": "Descriptor no válido: {error}",
        "en": "invalid descriptor: {error}",
    },
    "desc_two_path": {
        "es": "Usa un descriptor de dos ramas, recepción y cambio, como .../<0;1>/*.",
        "en": "use a two-path descriptor for receive and change, like .../<0;1>/*",
    },
    "desc_none": {
        "es": "Este directorio de datos no tiene descriptor (tgc init).",
        "en": "this data directory has no descriptor (tgc init)",
    },
    "cbf_peer_ip": {
        "es": "Par {peer!r} no válido: pon una dirección IP, con o sin puerto "
        "(192.168.1.10:8333 o [::1]:8333). Los nombres y las direcciones "
        ".onion no se pueden usar todavía.",
        "en": "invalid peer {peer!r}: give an IP address, with or without a port "
        "(192.168.1.10:8333 or [::1]:8333). Names and .onion addresses "
        "cannot be used yet",
    },
    "cbf_peer_port": {
        "es": "Par {peer!r} con un puerto no válido.",
        "en": "peer {peer!r} has an invalid port",
    },
    "cbf_with_electrum": {
        "es": "--peer y --birthday son para los filtros compactos: no van con "
        "--electrum.",
        "en": "--peer and --birthday are for compact block filters: they do not "
        "go with --electrum",
    },
    "cbf_birthday": {
        "es": "Altura de partida no válida: {birthday}.",
        "en": "invalid birthday height: {birthday}",
    },
    "cbf_no_peer": {
        "es": "Ningún par respondió en {seconds} s. Comprueba la red o pon un "
        "nodo con --peer IP:PUERTO.",
        "en": "no peer answered in {seconds} s. Check the network or give a "
        "node with --peer IP:PORT",
    },
    "cbf_no_filters": {
        "es": "Los pares no sirven filtros compactos. Un nodo Bitcoin Core "
        "los sirve con blockfilterindex=1 y peerblockfilters=1.",
        "en": "the peers do not serve compact block filters. A Bitcoin Core "
        "node serves them with blockfilterindex=1 and peerblockfilters=1",
    },
    "cbf_stalled": {
        "es": "La sincronización no avanzó en {seconds} s; vuelve a intentarlo.",
        "en": "the sync made no progress in {seconds} s; try again",
    },
    "cbf_few_peers": {
        "es": "Pocos de los nodos alcanzados sirven filtros compactos y la "
        "sincronización se detuvo. Vuelve a intentarlo, o indica un nodo "
        "con filtros con tgc net --peer.",
        "en": "too few of the nodes reached serve compact block filters and "
        "the sync stopped. Try again, or give a node with filters with "
        "tgc net --peer",
    },
    "cbf_lost_peers": {
        "es": "Se perdió la conexión con los pares a mitad de la "
        "sincronización; vuelve a intentarlo.",
        "en": "the connection to the peers was lost during the sync; try again",
    },
    "cbf_sync_error": {
        "es": "El par mandó cabeceras, filtros o un bloque que no encajan con "
        "la cadena guardada, incluso volviendo a leerla desde más atrás. Puede "
        "ser un par que falla; prueba con otro par. Detalle: {detail}",
        "en": "the peer sent headers, filters or a block that do not fit the "
        "saved chain, even when read again from further back. It may be a "
        "faulty peer; try another peer. Detail: {detail}",
    },
    "cbf_no_electrum": {
        "es": "Falta la dirección del servidor Electrum.",
        "en": "the Electrum server address is missing",
    },
    "cli_paste_descriptor": {
        "es": "Descriptor público: ",
        "en": "Public descriptor: ",
    },
    "cli_paste_xpub": {
        "es": "xpub de {kind}: ",
        "en": "{kind} xpub: ",
    },
    "cli_stdin_key_empty": {
        "es": "Falta una línea en la entrada estándar para un --descriptor - o "
        "--xpub TIPO:-.",
        "en": "a line is missing on the standard input for a --descriptor - or "
        "--xpub KIND:-",
    },
    "cli_net_electrum": {
        "es": "Fuente: {source}. Proxy: {proxy}. Servidor Electrum: {electrum}. "
        "Electrum sin Tor: {clearnet}.",
        "en": "Source: {source}. Proxy: {proxy}. Electrum server: {electrum}. "
        "Electrum without Tor: {clearnet}.",
    },
    "cli_net_cbf": {
        "es": "Fuente: {source}. Proxy: {proxy}. Nodos: {peers}.",
        "en": "Source: {source}. Proxy: {proxy}. Nodes: {peers}.",
    },
    "cli_net_clearnet_yes": {"es": "permitido", "en": "allowed"},
    "cli_net_clearnet_no": {"es": "no permitido", "en": "not allowed"},
    "cli_net_no_peers": {
        "es": "los que den las semillas DNS",
        "en": "those the DNS seeds give",
    },
    "cli_net_peers": {
        "es": "--peer y --no-peers no van juntos.",
        "en": "--peer and --no-peers do not go together",
    },
    "net_proxy": {
        "es": "Proxy {proxy!r} no válido: pon auto, none o IP:PUERTO (127.0.0.1:9050).",
        "en": "invalid proxy {proxy!r}: give auto, none or IP:PORT (127.0.0.1:9050)",
    },
    "net_electrum_url": {
        "es": "Servidor Electrum {url!r} no válido: pon tcp://HOST:PUERTO o "
        "ssl://HOST:PUERTO.",
        "en": "invalid Electrum server {url!r}: give tcp://HOST:PORT or "
        "ssl://HOST:PORT",
    },
    "net_onion_needs_tor": {
        "es": "{url} es una dirección .onion y Tor no responde en 127.0.0.1:9050 "
        "ni en 9150. Arranca Tor o Tor Browser, o pon el proxy con tgc net "
        "--proxy IP:PUERTO.",
        "en": "{url} is an .onion address and Tor does not answer on "
        "127.0.0.1:9050 or 9150. Start Tor or Tor Browser, or set the proxy "
        "with tgc net --proxy IP:PORT",
    },
    "net_clearnet_refused": {
        "es": "{url} no está en esta máquina ni en la red local, y Tor no "
        "responde en 127.0.0.1:9050 ni en 9150. Sin Tor, el servidor ve tu IP "
        "junto a todas tus direcciones. Arranca Tor o Tor Browser, o da el "
        "permiso con tgc net --allow-clearnet.",
        "en": "{url} is not on this machine or the local network, and Tor does "
        "not answer on 127.0.0.1:9050 or 9150. Without Tor the server sees "
        "your IP next to all your addresses. Start Tor or Tor Browser, or "
        "allow it with tgc net --allow-clearnet",
    },
    "net_clearnet_electrum_only": {
        "es": "El permiso para ir sin Tor es para un servidor Electrum; los "
        "filtros compactos van sin Tor sin pedirlo, con un aviso.",
        "en": "the permission to go without Tor is for an Electrum server; "
        "compact block filters go without Tor without asking, with a warning",
    },
    "net_mixed_peers": {
        "es": "Con Tor no se puede mezclar nodos locales y remotos: Tor no llega "
        "a la red local. Deja solo unos u otros, o pon --proxy none.",
        "en": "with Tor, local and remote nodes cannot be mixed: Tor does not "
        "reach the local network. Keep only one kind, or set --proxy none",
    },
    "net_no_seeds": {
        "es": "Tor no resolvió ninguna semilla DNS. Vuelve a intentarlo, pon un "
        "nodo con --peer IP:PUERTO o ve sin Tor con --proxy none.",
        "en": "Tor resolved no DNS seed. Try again, give a node with "
        "--peer IP:PORT or go without Tor with --proxy none",
    },
    "net_route_local": {
        "es": "Conexión directa a la propia máquina o a la red local.",
        "en": "Direct connection to this machine or the local network.",
    },
    "net_route_proxy": {
        "es": "Conexión por el proxy {proxy}.",
        "en": "Connection through the proxy {proxy}.",
    },
    "net_cbf_clearnet": {
        "es": "Sin Tor: los pares ven tu IP (no tus direcciones).",
        "en": "Without Tor: the peers see your IP (not your addresses).",
    },
    "net_electrum_clearnet": {
        "es": "Electrum sin Tor, con tu permiso: el servidor ve tu IP junto a "
        "todas tus direcciones.",
        "en": "Electrum without Tor, as you allowed: the server sees your IP "
        "next to all your addresses.",
    },
    "cbf_unconfirmed": {
        "es": "Filtros compactos: lo que no se ha confirmado todavía no se ve.",
        "en": "Compact block filters: what is not confirmed yet is not seen.",
    },
    "cbf_progress": {
        "es": "Descriptor {n} de {total}: filtros al {percent:.0f} % (bloque {height}).",
        "en": "Descriptor {n} of {total}: filters at {percent:.0f}% (block {height}).",
    },
    "desc_unknown_wallet": {
        "es": "Cartera desconocida {wallet!r}: usa {wallets}.",
        "en": "unknown wallet {wallet!r}: use {wallets}",
    },
    "desc_unknown_kind": {
        "es": "Tipo de cuenta desconocido {kind!r}: usa segwit o taproot.",
        "en": "unknown account kind {kind!r}: use segwit or taproot",
    },
    "desc_wasabi_network": {
        "es": "Wasabi no tiene cuentas en {network}: escribe la ruta a mano.",
        "en": "Wasabi has no accounts on {network}: give the path by hand",
    },
    "desc_no_xpub": {
        "es": "Falta al menos una xpub.",
        "en": "give at least one xpub",
    },
    "desc_kind_twice": {
        "es": "Cada tipo de cuenta (segwit, taproot) va una sola vez.",
        "en": "each account kind (segwit, taproot) goes only once",
    },
    "desc_fingerprint": {
        "es": "La huella maestra son 8 caracteres hexadecimales, como 73c5da0a.",
        "en": "the master fingerprint is 8 hexadecimal characters, like 73c5da0a",
    },
    "desc_path": {
        "es": "Ruta de derivación no válida {path!r}, debe ser como 84h/0h/0h.",
        "en": "invalid derivation path {path!r}, like 84h/0h/0h",
    },
    "desc_private_key": {
        "es": "Eso es una clave privada: pega la pública (xpub).",
        "en": "that is a private key: paste the public one (xpub)",
    },
    "desc_xpub_is_path": {
        "es": "En la clave {kind} hay una ruta ({text}); ahí va la clave pública de la cuenta, la que empieza por xpub o tpub.",
        "en": "the {kind} key field holds a path ({text}); it takes the account public key, the one starting with xpub or tpub",
    },
    "desc_bad_xpub": {
        "es": "La clave {kind} no es una xpub válida.",
        "en": "the {kind} key is not a valid xpub",
    },
    "desc_refused": {
        "es": "La clave {kind} es una {name}, que no es una cuenta de una sola "
        "clave SegWit nativa ni Taproot.",
        "en": "the {kind} key is a {name}, which is not a single-key native "
        "SegWit or Taproot account",
    },
    "desc_segwit_only": {
        "es": "Una {name} es una clave SegWit, no {kind}.",
        "en": "a {name} is a SegWit key, not a {kind} one",
    },
    "desc_key_main": {
        "es": "La clave {kind} es de mainnet ({name}), no de {network}: elige bitcoin.",
        "en": "the {kind} key is of mainnet ({name}), not of {network}: choose bitcoin",
    },
    "desc_key_test": {
        "es": "La clave {kind} es de una red de prueba ({name}): elige testnet, "
        "testnet4, signet o regtest.",
        "en": "the {kind} key is of a test network ({name}): choose testnet, "
        "testnet4, signet or regtest",
    },
    "desc_depth": {
        "es": "La clave {kind} está a profundidad {depth}, pero la ruta {path} "
        "tiene {steps} pasos: pega la xpub de la cuenta o corrige la ruta.",
        "en": "the {kind} key is at depth {depth}, but the path {path} has "
        "{steps} steps: paste the account xpub, or fix the path",
    },
    "desc_child": {
        "es": "La clave {kind} es la hija {child}, pero la ruta {path} acaba en "
        "{last}.",
        "en": "the {kind} key is the child {child}, but the path {path} ends in {last}",
    },
    "desc_kind_value": {
        "es": "{option} lleva TIPO:VALOR con TIPO segwit o taproot, no {kind!r}.",
        "en": "{option} takes KIND:VALUE with KIND segwit or taproot, got {kind!r}",
    },
    "desc_path_alone": {
        "es": "--path {kind} no tiene ninguna --xpub de ese tipo.",
        "en": "--path {kind} has no --xpub of that kind",
    },
    "cli_nothing_assigned": {
        "es": "Ninguna etiqueta asigna un origen nuevo.",
        "en": "No label assigns a new origin.",
    },
    "cli_written": {
        "es": "Escritos {n} registros en {path}. Este archivo no va cifrado.",
        "en": "Wrote {n} records to {path}. This file is not encrypted.",
    },
    "cli_summary_both": {
        "es": "--summary y --no-summary no van juntos.",
        "en": "--summary and --no-summary do not go together",
    },
    "cli_summary_reveals": {
        "es": "Aviso: el resumen de cada etiqueta revela el genoma de la moneda a quien vea el archivo. No lo incluyas si lo vas a compartir.",
        "en": "Warning: the summary in each label reveals the coin's genome to anyone who sees the file. Leave it out if you will share it.",
    },
    "cli_exists": {
        "es": "{path} ya existe: usa --force para sobrescribirlo.",
        "en": "{path} already exists: use --force to overwrite it.",
    },
    "cli_unknown_coin": {
        "es": "{coin} no es una moneda propia sin gastar de la cartera.",
        "en": "{coin} is not an unspent own coin of the wallet.",
    },
    "cli_unknown_own_coin": {
        "es": "{coin} no es una moneda propia de la cartera.",
        "en": "{coin} is not an own coin of the wallet.",
    },
    "founder_unnamed": {
        "es": "un depósito sin nombre ({id})",
        "en": "an unnamed deposit ({id})",
    },
    "founder_payee": {
        "es": "quien recibió el pago {id}",
        "en": "whoever received payment {id}",
    },
    "profile_name_strict": {"es": "Máxima privacidad", "en": "Maximum privacy"},
    "profile_name_standard": {"es": "Por defecto", "en": "Default"},
    "profile_name_economy": {"es": "Ahorro", "en": "Economy"},
    "profile_with_changes": {
        "es": "{name}, con cambios",
        "en": "{name}, with changes",
    },
    "cli_profile_active": {
        "es": "Perfil activo: {name}.",
        "en": "Active profile: {name}.",
    },
    "cli_profile_changed": {
        "es": "Perfil activo: {name}, con cambios:",
        "en": "Active profile: {name}, with changes:",
    },
    "cli_profile_change": {
        "es": "- {field}: {value} (de serie: {default})",
        "en": "- {field}: {value} (built-in: {default})",
    },
    "cli_profile_saved": {"es": "Guardado.", "en": "Saved."},
    "cli_profile_bad_change": {
        "es": "Cambio no válido: {item}. Se escribe campo=valor; campos: {fields}.",
        "en": "Invalid change: {item}. Write field=value; fields: {fields}.",
    },
    "cli_profile_allowed": {
        "es": "se admite {allowed}",
        "en": "allowed: {allowed}",
    },
    "cli_profile_mix": {
        "es": (
            "Tabla de mezclas: identificado {identified}, rastro financiero "
            "{trail}, sin rastro {untraced}, rastro con sin rastro {cross}; "
            "identificado con otro grupo, siempre R1. Hermanas de coinjoin "
            "(R4 y R8): {sisters}."
        ),
        "en": (
            "Mixing table: identified {identified}, financial trail {trail}, "
            "untraced {untraced}, trail with untraced {cross}; identified with "
            "another group, always R1. Coinjoin sisters (R4 and R8): "
            "{sisters}."
        ),
    },
    "cli_mix_free": {"es": "libre", "en": "free"},
    "cli_mix_cost": {"es": "con coste", "en": "at a cost"},
    "cli_mix_block": {"es": "bloqueo", "en": "block"},
    "cli_sisters_warn": {"es": "aviso fuerte", "en": "strong warning"},
    "cli_sisters_block": {"es": "bloqueo", "en": "block"},
    "cli_profile_bad_value": {
        "es": "Valor no válido en {item}: {error}.",
        "en": "Invalid value in {item}: {error}.",
    },
    "cli_profile_scenario": {
        "es": "{path} es un archivo de escenario: no guarda el perfil activo. Copia la cartera a un archivo propio.",
        "en": "{path} is a scenario file: it does not keep an active profile. Copy the wallet to a file of your own.",
    },
    "cli_unknown_profile": {
        "es": "Perfil desconocido: {profile}. Disponibles: {available}.",
        "en": "Unknown profile: {profile}. Available: {available}.",
    },
    "cli_error": {"es": "Error: {error}", "en": "Error: {error}"},
    "cli_initialized": {
        "es": "Directorio de datos {path} creado con {n} descriptor(es) en {network}. Siguiente paso: tgc sync {path}",
        "en": "Data directory {path} created with {n} descriptor(s) on {network}. Next: tgc sync {path}",
    },
    "cli_init_keys": {
        "es": "Da los descriptores (--descriptor) o la huella y los xpub "
        "(--fingerprint y --xpub, con --wallet o --path), no las dos cosas.",
        "en": "Give the descriptors (--descriptor) or the fingerprint and the xpubs "
        "(--fingerprint and --xpub, with --wallet or --path), not both.",
    },
    "cli_composed": {
        "es": "Descriptores compuestos con la huella y los xpub:",
        "en": "Descriptors composed from the fingerprint and the xpubs:",
    },
    "store_wrong_password": {
        "es": "Contraseña incorrecta para {path} (o el archivo está dañado). No se ha tocado nada.",
        "en": "wrong password for {path} (or the file is damaged). Nothing was touched.",
    },
    "cli_password_prompt": {
        "es": "Contraseña de {path}: ",
        "en": "Password of {path}: ",
    },
    "cli_password_new": {
        "es": "Contraseña nueva de {path} (Enter para ninguna): ",
        "en": "New password of {path} (Enter for none): ",
    },
    "cli_password_repeat": {
        "es": "Repítela: ",
        "en": "Repeat it: ",
    },
    "cli_password_mismatch": {
        "es": "Las dos contraseñas no coinciden.",
        "en": "the two passwords do not match",
    },
    "cli_password_no_tty": {
        "es": "No hay terminal para pedir la contraseña: pásala por la entrada estándar con --password-stdin.",
        "en": "no terminal to ask for the password: pass it on standard input with --password-stdin",
    },
    "cli_password_stdin_empty": {
        "es": "--password-stdin: falta una línea con la contraseña en la entrada estándar.",
        "en": "--password-stdin: a line with the password is missing on standard input",
    },
    "cli_no_password": {
        "es": "Sin contraseña, cualquiera que copie este directorio lo lee. Puedes ponerla después con: tgc passwd {path}",
        "en": "Without a password, anyone who copies this directory reads it. You can set one later with: tgc passwd {path}",
    },
    "cli_plain_store": {
        "es": "Aviso: {path} no está cifrado (es de una versión anterior). Cífralo con: tgc encrypt {path}",
        "en": "Warning: {path} is not encrypted (it is from an earlier version). Encrypt it with: tgc encrypt {path}",
    },
    "cli_password_changed": {
        "es": "Contraseña cambiada.",
        "en": "Password changed.",
    },
    "cli_passwd_plain": {
        "es": "{path} no está cifrado todavía: tgc encrypt {path}",
        "en": "{path} is not encrypted yet: tgc encrypt {path}",
    },
    "cli_already_encrypted": {
        "es": "{path} ya está cifrado.",
        "en": "{path} is already encrypted.",
    },
    "cli_encrypt_checked": {
        "es": "Copia cifrada hecha y comprobada tabla a tabla. Se borrarán estos archivos sin cifrar: {files}.",
        "en": "Encrypted copy made and checked table by table. These plain files will be deleted: {files}.",
    },
    "cli_encrypt_confirm": {
        "es": "¿Borrarlos y usar la copia cifrada? [s/N] ",
        "en": "Delete them and use the encrypted copy? [y/N] ",
    },
    "cli_encrypt_no_tty": {
        "es": "No hay terminal para confirmar: repite con --yes para borrar los archivos sin cifrar.",
        "en": "no terminal to confirm: repeat with --yes to delete the plain files",
    },
    "cli_encrypt_kept": {
        "es": "No se ha borrado nada: el directorio sigue sin cifrar.",
        "en": "Nothing was deleted: the directory is still not encrypted.",
    },
    "cli_encrypted": {
        "es": "{path} está cifrado. El próximo tgc sync vuelve a leer la cadena entera, como siempre. Lo borrado puede seguir siendo recuperable en el disco hasta que se sobrescriba.",
        "en": "{path} is encrypted. The next tgc sync reads the whole chain again, as always. What was deleted may stay recoverable on the disk until it is overwritten.",
    },
    "cli_already_initialized": {
        "es": "{path} ya tiene una cartera; no se sobrescribe.",
        "en": "{path} already holds a wallet; it is not overwritten.",
    },
    "cli_not_initialized": {
        "es": "{path} no tiene descriptores; ejecuta antes tgc init.",
        "en": "{path} has no descriptors; run tgc init first.",
    },
    "cli_synced": {
        "es": "Sincronizado hasta el bloque {tip}: {txs} transacciones, {unspent} monedas sin gastar.",
        "en": "Synced up to block {tip}: {txs} transactions, {unspent} unspent coins.",
    },
    "cli_unlabelled": {
        "es": "{n} depósito(s) sin etiquetar: no se pueden gastar hasta etiquetarlos (tgc label).",
        "en": "{n} unlabelled deposit(s): they cannot be spent until labelled (tgc label).",
    },
    "sync_pending_coinjoin": {
        "es": "{txid} parece un coinjoin: cuenta como transacción normal hasta que lo confirmes (tgc coinjoin confirm).",
        "en": "{txid} looks like a coinjoin: it counts as a normal transaction until you confirm it (tgc coinjoin confirm).",
    },
    "sync_payjoin_received": {
        "es": "{txid} es un payjoin recibido: trae {amount} sats de quien pagó, que hay que etiquetar antes de gastar sus salidas (tgc label {txid}).",
        "en": "{txid} is a received payjoin: it brings {amount} sats from the payer, which must be labelled before spending its outputs (tgc label {txid}).",
    },
    "sync_payjoin_sent": {
        "es": "{txid} es un payjoin enviado: la entrada de quien cobró no es tuya y no entra en tus monedas.",
        "en": "{txid} is a sent payjoin: the payee's input is not yours and does not enter your coins.",
    },
    "payjoin_merged_groups": {
        "es": "El payjoin {txid} juntó tus monedas del grupo {own} con un pago del grupo {incoming}: desde ahí sus salidas son del grupo {result}.",
        "en": "Payjoin {txid} joined your coins of group {own} with a payment of group {incoming}: from there its outputs are of group {result}.",
    },
    "payjoin_undid_mix": {
        "es": "Sale de un payjoin que cobraste: quien pagó sabe qué moneda aportaste, así que su mezcla (A = {before} frente a la cadena) no cuenta frente a él ni en esta salida.",
        "en": "It comes from a payjoin you received: the payer knows which coin you added, so its mixing (A = {before} against the chain) does not count against them nor in this output.",
    },
    "cli_labelled": {
        "es": "{ref}: origen {tag}.",
        "en": "{ref}: origin {tag}.",
    },
    "cli_bad_class": {
        "es": "Clase desconocida: {cls}. Clases: {classes}.",
        "en": "Unknown class: {cls}. Classes: {classes}.",
    },
    "cli_unknown_ref": {
        "es": "{ref} no es un depósito de esta cartera.",
        "en": "{ref} is not a deposit of this wallet.",
    },
    "cli_no_candidates": {
        "es": "No hay transacciones con forma de coinjoin.",
        "en": "No transaction looks like a coinjoin.",
    },
    "cli_candidate": {
        "es": "{txid} [{status}] {own} entrada(s) tuya(s), {foreign} ajena(s); salidas iguales: {k}",
        "en": "{txid} [{status}] {own} own input(s), {foreign} foreign; equal outputs: {k}",
    },
    "cli_candidate_set": {
        "es": "{txid}: {status}.",
        "en": "{txid}: {status}.",
    },
    "cli_no_qt": {
        "es": "La interfaz necesita Qt, que no está instalado. Instálalo con: pip install 'thegreycow[gui]'",
        "en": "The interface needs Qt, which is not installed. Install it with: pip install 'thegreycow[gui]'",
    },
    "cli_no_such_path": {
        "es": "{path} no existe.",
        "en": "{path} does not exist.",
    },
    "cli_max_no_block": {
        "es": "Máximo sin bloqueo: {amount} sats con {coins} (comisión {fee}). Veredicto: {verdict}.",
        "en": "Most without a block: {amount} sats with {coins} (fee {fee}). Verdict: {verdict}.",
    },
    "cli_max_no_serious": {
        "es": "Máximo sin aviso grave: {amount} sats con {coins} (comisión {fee}). Veredicto: {verdict}.",
        "en": "Most without a serious warning: {amount} sats with {coins} (fee {fee}). Verdict: {verdict}.",
    },
    "cli_max_no_warning": {
        "es": "Máximo sin ningún aviso: {amount} sats con {coins} (comisión {fee}). Veredicto: {verdict}.",
        "en": "Most without any warning: {amount} sats with {coins} (fee {fee}). Verdict: {verdict}.",
    },
    "cli_max_no_warning_none": {
        "es": "Sin ningún aviso no se puede enviar nada con el perfil {profile}.",
        "en": "Nothing can be sent without any warning under the {profile} profile.",
    },
    "cli_max_totals": {
        "es": "Saldo total: {total} sats. Gastable en varias transacciones: {spendable} sats.",
        "en": "Total balance: {total} sats. Spendable in several transactions: {spendable} sats.",
    },
    "cli_pocket": {
        "es": "Bolsillo {n} ({group}): {total} sats en {count}. Gastarlo entero: {verdict}, {bits} bits.",
        "en": "Pocket {n} ({group}): {total} sats in {count}. Spending it whole: {verdict}, {bits} bits.",
    },
    "cli_pocket_coins": {
        "es": "  Monedas: {coins}.",
        "en": "  Coins: {coins}.",
    },
    "cli_pocket_max": {
        "es": "  En una transacción, sin bloqueo: {amount} sats con {count} ({coins}).",
        "en": "  In one transaction, without a block: {amount} sats with {count} ({coins}).",
    },
    "cli_pocket_max_none": {
        "es": "  En una transacción no se puede enviar nada: las monedas no cubren la comisión.",
        "en": "  Nothing can be sent in one transaction: the coins do not cover the fee.",
    },
    "cli_pocket_apart": {
        "es": "Aparte: {coin} ({rules}), no se puede gastar ni sola.",
        "en": "Apart: {coin} ({rules}), it cannot be spent even alone.",
    },
    "cli_pocket_apart_waiting": {
        "es": "Aparte: {coin} (sin confirmar), hasta su primera confirmación.",
        "en": "Apart: {coin} (unconfirmed), until its first confirmation.",
    },
    "cli_pocket_apart_left": {
        "es": "Aparte: {coin} ({rules}), no se puede gastar ni sola. Necesita {rounds} más para madurar.",
        "en": "Apart: {coin} ({rules}), it cannot be spent even alone. It needs {rounds} more to mature.",
    },
    "cli_pockets_none": {
        "es": "No hay ninguna moneda gastable: no hay bolsillos.",
        "en": "No coin can be spent: there are no pockets.",
    },
    "excl_r0": {
        "es": "{coin} no tiene etiqueta: exclúyela hasta saber de dónde viene.",
        "en": "{coin} has no label: exclude it until you know where it comes from.",
    },
    "excl_r0_payee": {
        "es": "{coin} es el cambio de un pago sin declarar ({txids}): exclúyela hasta decir a quién pagaste.",
        "en": "{coin} is the change of an undeclared payment ({txids}): exclude it until you say whom you paid.",
    },
    "excl_r1": {
        "es": "{coin} es del grupo {group} y esta ronda es para el grupo {target}: juntarlos contaminaría todas las salidas.",
        "en": "{coin} belongs to the {group} group and this round is for the {target} group: joining them would taint every output.",
    },
    "excl_r1_alone": {
        "es": "{coin} ya junta en su historia monedas de grupos distintos: cualquier ronda en la que entre queda contaminada.",
        "en": "{coin} already joins coins of different groups in its history: any round it goes into is tainted.",
    },
    "excl_r2": {
        "es": "{coin} deshace la mezcla de {mixed}: no deben entrar juntas.",
        "en": "{coin} undoes the mix of {mixed}: they must not go in together.",
    },
    "excl_r2_toxic": {
        "es": "{coin} es el cambio tóxico de la ronda de {mixed}: entrar juntas deshace la mezcla. Se queda {mixed}, que es la que gana con la ronda.",
        "en": "{coin} is the toxic change of the round of {mixed}: going in together undoes the mix. {mixed} stays, since it is the one the round helps.",
    },
    "excl_r2_mature": {
        "es": "{coin} ya está madura y entrar con {other} desharía su mezcla: sale {coin} y entra {other}, que es la que necesita la ronda.",
        "en": "{coin} is already mature and going in with {other} would undo its mix: {coin} leaves and {other}, the one that needs the round, goes in.",
    },
    "excl_mature": {
        "es": "{coin} ya está madura en el perfil {profile}: remezclarla cuesta comisión sin hacerle falta (recomendado, no obligatorio).",
        "en": "{coin} is already mature under the {profile} profile: remixing it costs a fee it does not need (advised, not required).",
    },
    "excl_mature_fee": {
        "es": "{coin} ya está madura en el perfil {profile}: remezclarla cuesta unos {fee} sats por ronda sin hacerle falta (recomendado, no obligatorio).",
        "en": "{coin} is already mature under the {profile} profile: remixing it costs about {fee} sats per round it does not need (advised, not required).",
    },
    "excl_wait": {
        "es": "{coin} es la única moneda de su grupo que necesita la ronda: espera a otra para compartir ronda y su sobrante, como mucho {blocks} desde que se confirmó (recomendado, no obligatorio).",
        "en": "{coin} is the only coin of its group that needs the round: it waits for another one to share a round and its leftover, at most {blocks} after it confirmed (advised, not required).",
    },
    "excl_wait_forever": {
        "es": "{coin} es la única moneda de su grupo que necesita la ronda: espera a que llegue otra para compartir ronda y su sobrante (recomendado, no obligatorio).",
        "en": "{coin} is the only coin of its group that needs the round: it waits until another one comes, to share a round and its leftover (advised, not required).",
    },
    "cli_excl_group": {
        "es": "Esta ronda es para el grupo {group}: es el más sensible de los que tienen algo sin madurar.",
        "en": "This round is for the {group} group: the most sensitive one with something left to mature.",
    },
    "cli_excl_group_chosen": {
        "es": "Esta ronda es para el grupo {group}, el que has elegido.",
        "en": "This round is for the {group} group, the one you picked.",
    },
    "cli_excl_none_group": {
        "es": "Ninguna moneda tiene etiqueta: no se puede elegir grupo.",
        "en": "No coin has a label: no group can be picked.",
    },
    "cli_excl_hard": {
        "es": "Exclúyelas de la ronda (obligatorio):",
        "en": "Exclude them from the round (required):",
    },
    "cli_excl_soft": {
        "es": "Mejor excluirlas también (recomendado):",
        "en": "Better exclude these too (advised):",
    },
    "cli_excl_item": {
        "es": "  {outpoint}  {amount} sats  {label}  ({rule}) {reason}",
        "en": "  {outpoint}  {amount} sats  {label}  ({rule}) {reason}",
    },
    "cli_excl_keep": {
        "es": "Pueden entrar juntas: {coins}.",
        "en": "These can go in together: {coins}.",
    },
    "cli_excl_keep_none": {
        "es": "No queda ninguna moneda para la ronda.",
        "en": "No coin is left for the round.",
    },
    "cli_excl_nothing": {
        "es": "No hace falta excluir nada.",
        "en": "Nothing needs to be excluded.",
    },
    "cli_excl_rpc": {
        "es": "Llamadas al RPC de Wasabi (ejecútalas tú; TheGreyCow no se conecta a Wasabi). Si tu RPC tiene usuario y contraseña, añade --user usuario a cada curl y curl te pedirá la contraseña (no la escribas en la orden: quedaría en el historial del shell):",
        "en": "Calls to Wasabi's RPC (run them yourself; TheGreyCow does not connect to Wasabi). If your RPC has a user and password, add --user user to each curl and curl will ask for the password (do not type it in the command: it would stay in the shell history):",
    },
    "cli_max_none": {
        "es": "No se puede enviar nada sin bloqueo con el perfil {profile}.",
        "en": "Nothing can be sent without a block under the {profile} profile.",
    },
    "cli_max_no_serious_none": {
        "es": "Sin aviso grave no se puede enviar nada con el perfil {profile}.",
        "en": "Nothing can be sent without a serious warning under the {profile} profile.",
    },
    "cli_max_unconfirmed": {
        "es": "  Incluye monedas sin confirmar: {coins}.",
        "en": "  Includes unconfirmed coins: {coins}.",
    },
    "cli_max_sending": {
        "es": "Se envía el máximo sin aviso grave: {amount} sats.",
        "en": "Sending the most without a serious warning: {amount} sats.",
    },
    "cli_pending_note": {
        "es": "Nota: {txid} tiene forma de coinjoin y está sin confirmar. De ella descienden: {coins}. Mientras no la confirmes, se trata como una transacción normal (lo más pesimista) y el veredicto puede cambiar. Para decidir: tgc coinjoin confirm {dir} {txid} o tgc coinjoin reject {dir} {txid}.",
        "en": "Note: {txid} looks like a coinjoin and is not confirmed yet. These coins descend from it: {coins}. Until you confirm it, it counts as a normal transaction (the most pessimistic reading) and the verdict may change. To decide: tgc coinjoin confirm {dir} {txid} or tgc coinjoin reject {dir} {txid}.",
    },
    "cli_not_candidate": {
        "es": "{txid} no es una candidata a coinjoin.",
        "en": "{txid} is not a coinjoin candidate.",
    },
    "cli_no_proposal": {
        "es": "No hay ninguna combinación que pague {amount} sats sin bloqueo con el perfil {profile}.",
        "en": "No combination pays {amount} sats without a block under the {profile} profile.",
    },
    "cli_left_out": {
        "es": "Sin usar por elección tuya: {coins}.",
        "en": "Not used, as you asked: {coins}.",
    },
    "cli_waiting": {
        "es": "Sin usar hasta que se confirmen: {coins} (recibidas de otros o de una transacción con entradas ajenas).",
        "en": "Not used until they confirm: {coins} (received from others or from a transaction with foreign inputs).",
    },
    "cli_waiting_could_pay": {
        "es": "Con {sats} sats más que esperan su primera confirmación se podría pagar.",
        "en": "With {sats} more sats that wait for their first confirmation it could be paid.",
    },
    "cli_proposal_unconfirmed": {
        "es": "  Usa cambio tuyo sin confirmar: {coins}.",
        "en": "  Uses your own unconfirmed change: {coins}.",
    },
    "cli_eval_waiting": {
        "es": "Sin confirmar: el Selector no usa {coins} hasta que se confirme.",
        "en": "Unconfirmed: the Selector does not use {coins} until it confirms.",
    },
    "cli_exclude_unknown": {
        "es": "--exclude {coin}: no es una moneda gastable de esta cartera.",
        "en": "--exclude {coin}: not a spendable coin of this wallet.",
    },
    "cli_excluded": {
        "es": "Fuera de la selección: {coin} ({rules}).",
        "en": "Left out: {coin} ({rules}).",
    },
    "cli_excluded_left": {
        "es": "Fuera de la selección: {coin} ({rules}). Rondas que le faltan para madurar: {rounds}.",
        "en": "Left out: {coin} ({rules}). Rounds it still needs to mature: {rounds}.",
    },
    "cli_proposal": {
        "es": "Opción {n}: {coins}",
        "en": "Option {n}: {coins}",
    },
    "cli_proposal_cost": {
        "es": "  Coste total {total} sats: privacidad {privacy} ({bits} bits), comisión {fee}, cambio {change} (gastarlo después: {change_cost}). Veredicto: {verdict}.",
        "en": "  Total cost {total} sats: privacy {privacy} ({bits} bits), fee {fee}, change {change} (spending it later: {change_cost}). Verdict: {verdict}.",
    },
    "cli_psbt_written": {
        "es": "PSBT de la opción {n} escrita en {path} (txid {txid}). Fírmala en tu cartera fría. Este archivo no va cifrado.",
        "en": "PSBT of option {n} written to {path} (txid {txid}). Sign it in your cold wallet. This file is not encrypted.",
    },
    "cli_bad_choice": {
        "es": "No hay opción {n}.",
        "en": "There is no option {n}.",
    },
    "cli_needs_data_dir": {
        "es": "{command} necesita un directorio de datos (tgc init), no un archivo de cartera.",
        "en": "{command} needs a data directory (tgc init), not a wallet file.",
    },
    # BIP-329 warnings
    "label_duplicate": {
        "es": "{ref} aparece más de una vez ({detail}): se usa el último registro.",
        "en": "{ref} appears more than once ({detail}): the last record is used.",
    },
    "label_unknown_class": {
        "es": "{ref}: {detail} no es una clase de origen conocida y se ignora.",
        "en": "{ref}: {detail} is not a known origin class and is ignored.",
    },
    "label_conflicting_tags": {
        "es": "{ref} tiene marcas distintas ({detail}): queda sin etiquetar.",
        "en": "{ref} has different tags ({detail}): it stays unlabelled.",
    },
    "label_tag_not_on_root": {
        "es": "{ref} no es un depósito: su genética se calcula y la marca se ignora.",
        "en": "{ref} is not a deposit: its genetics are computed and the tag is ignored.",
    },
    "label_wallet_file_wins": {
        "es": "{ref} ya tiene fundador en el archivo de cartera: se mantiene y se ignora {detail}.",
        "en": "{ref} already has a founder in the wallet file: it is kept and {detail} is ignored.",
    },
    "label_unknown_ref_kept": {
        "es": "{ref} aún no está en la cartera: su etiqueta queda guardada y se aplicará cuando sincronices y aparezca.",
        "en": "{ref} is not in the wallet yet: its label is kept and will apply when you sync and it shows up.",
    },
    "label_unknown_ref": {
        "es": "{ref} no está en la cartera: su marca se ignora.",
        "en": "{ref} is not in the wallet: its tag is ignored.",
    },
    "label_too_long": {
        "es": "{ref}: con el resumen la etiqueta pasaría de 255 caracteres; se exporta sin resumen.",
        "en": "{ref}: with the summary the label would exceed 255 characters; it is exported without one.",
    },
}


def _merged(*catalogs: Mapping[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """The catalogs in one. A repeated key would silently replace a
    sentence, so it fails at import time instead."""
    merged: dict[str, dict[str, str]] = {}
    for catalog in catalogs:
        repeated = sorted(merged.keys() & catalog.keys())
        if repeated:
            raise RuntimeError(f"repeated message keys: {', '.join(repeated)}")
        merged.update(catalog)
    return merged


REV_MESSAGES: dict[str, dict[str, str]] = {
    "founder_revelation": {"es": "revelación {name}", "en": "revelation {name}"},
    "cli_cost_leak": {
        "es": "Coste: {bits} bits ({sats} sats). Cadena {chain}, destinatario {recipient}, filtración {leak}.",
        "en": "Cost: {bits} bits ({sats} sats). Chain {chain}, recipient {recipient}, leak {leak}.",
    },
    "cli_anonset_leak": {
        "es": "Posibles orígenes: cadena {chain}, destinatario {recipient}, filtración {leak}",
        "en": "Possible origins: chain {chain}, recipient {recipient}, leak {leak}",
    },
    "cli_revealed": {
        "es": "Revelada ({names}): quien tenga esos datos sabe que es tuya. No se puede deshacer; un coinjoin o un roundtrip solo protege lo que salga de él.",
        "en": "Revealed ({names}): whoever holds that data knows it is yours. It cannot be undone; a coinjoin or a roundtrip only protects what comes out of it.",
    },
    "explain_leak": {
        "es": "Quien tenga los datos de la revelación {names} sabe que parte de estas monedas es tuya: al juntarlas, también sabrá que el resto es tuyo.",
        "en": "Whoever holds the data of revelation {names} knows part of these coins is yours: joining them tells them the rest is yours too.",
    },
    "cli_reveal_bad_name": {
        "es": "nombre de revelación no válido: {name}. Usa minúsculas, cifras y guiones, hasta 32",
        "en": "not a valid revelation name: {name}. Use lowercase letters, digits and dashes, up to 32",
    },
    "cli_reveal_nothing": {
        "es": "no hay ninguna referencia: da direcciones, txid:vout o txid, o un archivo con --file",
        "en": "no references: give addresses, txid:vout or txid, or a file with --file",
    },
    "cli_reveal_unknown": {
        "es": "no hay ninguna revelación {name}",
        "en": "there is no revelation {name}",
    },
    "cli_reveal_done": {
        "es": "Revelación {name}: {added} nuevas, {already} ya estaban.",
        "en": "Revelation {name}: {added} new, {already} already there.",
    },
    "cli_reveal_foreign": {
        "es": "{n} referencias no son de tu cartera: no se han guardado.",
        "en": "{n} references are not of your wallet: they were not kept.",
    },
    "cli_reveal_malformed": {
        "es": "{n} filas sin una dirección, txid:vout ni txid: se han saltado.",
        "en": "{n} rows without an address, txid:vout or txid: skipped.",
    },
    "cli_reveal_coins": {
        "es": "Con lo que la cadena ya enlaza, quedan reveladas {coins} monedas ({unspent} sin gastar).",
        "en": "With what the chain already links, {coins} coins are revealed ({unspent} unspent).",
    },
    "cli_reveal_dropped": {
        "es": "Revelación {name} deshecha: {n} marcas quitadas. Si esos datos se filtraron de verdad, siguen filtrados.",
        "en": "Revelation {name} undone: {n} marks removed. If that data really leaked, it still has.",
    },
    "cli_reveal_none": {"es": "No hay revelaciones.", "en": "No revelations."},
    "cli_reveal_row": {
        "es": "{name}: {refs} referencias, {coins} monedas reveladas ({unspent} sin gastar)",
        "en": "{name}: {refs} references, {coins} coins revealed ({unspent} unspent)",
    },
}


MESSAGES = _merged(BASE_MESSAGES, CUT_MESSAGES, REV_MESSAGES)
