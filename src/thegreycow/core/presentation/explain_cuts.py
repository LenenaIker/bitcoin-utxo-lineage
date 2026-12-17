"""Texts about roundtrips (``Cut`` in the code), merged into
``explain_messages.MESSAGES``. Same conventions: ``str.format`` fields, numbers
already formatted."""

from __future__ import annotations

CUT_MESSAGES: dict[str, dict[str, str]] = {
    "R7_alone_cut": {
        "es": "{coin} vuelve de un roundtrip débil de {change}, el cambio de un pago: el comercio al que pagaste puede saber que es tuya.",
        "en": "{coin} came back from a weak roundtrip of {change}, the change of a payment: the merchant you paid can tell it is yours.",
    },
    "R7_merge_cut": {
        "es": "{coin} vuelve de un roundtrip débil de {change}, el cambio de un pago: el comercio al que pagaste puede saber que esta otra moneda también es tuya.",
        "en": "{coin} came back from a weak roundtrip of {change}, the change of a payment: the merchant you paid can tell this other coin is yours too.",
    },
    "cut_R0": {
        "es": "{coin} viene de un depósito sin etiquetar: etiquétalo antes del roundtrip, o la vuelta heredará el hueco.",
        "en": "{coin} comes from an unlabelled deposit: label it before the roundtrip, or the return will inherit the gap.",
    },
    "cut_R0_payee": {
        "es": "{coin} es el cambio de un pago sin declarar ({txids}): di a quién pagaste antes del roundtrip.",
        "en": "{coin} is the change of an undeclared payment ({txids}): say whom you paid before the roundtrip.",
    },
    "cut_R1": {
        "es": "Mete en el mismo roundtrip monedas de grupos distintos ({groups}): el servicio las ve juntas y la vuelta queda con los dos grupos.",
        "en": "It puts coins of different groups in the same roundtrip ({groups}): the service sees them together and the return keeps both groups.",
    },
    "cut_R1_same_group": {
        "es": "Mete en el mismo roundtrip orígenes del grupo {group} que el perfil no deja juntar ({pairs}).",
        "en": "It puts in the same roundtrip origins of the {group} group that the profile keeps apart ({pairs}).",
    },
    "cut_related": {
        "es": "{pairs}: son hermanas o tienen un antepasado común. El servicio del roundtrip las ve juntas aunque la cadena no; mejor en roundtrips distintos o separadas en el tiempo.",
        "en": "{pairs}: they are sisters or have a common ancestor. The roundtrip's service sees them together even if the chain does not; better in different roundtrips or apart in time.",
    },
    "cut_wait": {
        "es": "{coin} está sin confirmar: espera a que se confirme.",
        "en": "{coin} is unconfirmed: wait until it confirms.",
    },
    "cut_small": {
        "es": "{coin} tiene {amount} sats, menos que el mínimo para un roundtrip ({min}): la comisión se come buena parte y conviene más remezclarla o esperar.",
        "en": "{coin} has {amount} sats, below the minimum for a roundtrip ({min}): the fee eats much of it; remixing or waiting is better.",
    },
    "cut_taken": {
        "es": "{coin} ya está en el roundtrip {cut}.",
        "en": "{coin} is already in roundtrip {cut}.",
    },
    "cut_weak_soon": {
        "es": "El roundtrip {cut} volvió {wait} después de la última salida, menos de los {min} que piden los ajustes: un observador puede casar la ida con la vuelta. La vuelta conserva la ascendencia de lo enviado.",
        "en": "Roundtrip {cut} came back {wait} after its last outgoing transaction, fewer than the {min} the settings ask for: an observer can match the way out with the way back. The return keeps the ancestry of what was sent.",
    },
    "cut_weak_amount": {
        "es": "En el roundtrip {cut}, la vuelta {tx} se parece demasiado a lo que salió con {coin} (menos de un {pct} % de diferencia): un observador puede casarlas. La vuelta conserva la ascendencia de lo enviado.",
        "en": "In roundtrip {cut}, return {tx} is too close to what went out with {coin} (less than {pct} % apart): an observer can match them. The return keeps the ancestry of what was sent.",
    },
    "cut_pending": {
        "es": "El roundtrip {cut} tiene algo sin confirmar: hasta que se confirme se trata como débil.",
        "en": "Roundtrip {cut} has something unconfirmed: until it confirms it counts as weak.",
    },
    "cut_strong": {
        "es": "El roundtrip {cut} es fuerte: la vuelta no conserva la ascendencia de lo enviado, pero sí su grupo.",
        "en": "Roundtrip {cut} is strong: the return does not keep the ancestry of what was sent, but it keeps its group.",
    },
    "cut_orphan": {
        "es": "El roundtrip {cut} tiene vueltas pero nada enviado: cuentan como depósitos sin etiquetar.",
        "en": "Roundtrip {cut} has returns but nothing sent: they count as unlabelled deposits.",
    },
    "cut_hot_wallet": {
        "es": "No borres la cartera caliente del roundtrip {cut} hasta que la vuelta esté confirmada y se cierren las ventanas de reembolso del servicio.",
        "en": "Do not delete the hot wallet of roundtrip {cut} until the return is confirmed and the service's refund windows have closed.",
    },
    "cut_state_planned": {
        "es": "previsto (no ha salido nada)",
        "en": "planned (nothing sent)",
    },
    "cut_state_open": {
        "es": "abierto (esperando la vuelta)",
        "en": "open (waiting for the return)",
    },
    "cut_state_returned": {"es": "vuelto", "en": "returned"},
    "cut_offer_block": {"es": "solo ante bloqueo", "en": "only before a block"},
    "cut_offer_serious": {
        "es": "también ante aviso fuerte",
        "en": "also before a strong warning",
    },
    "cli_cut_bad_id": {
        "es": "Id de roundtrip no válido: {id}. Usa minúsculas, cifras y guiones, hasta 16.",
        "en": "Invalid roundtrip id: {id}. Use lowercase letters, digits and dashes, up to 16.",
    },
    "cli_cut_exists": {
        "es": "Ya hay un roundtrip {id}.",
        "en": "There is already a roundtrip {id}.",
    },
    "cli_cut_unknown": {
        "es": "No hay ningún roundtrip {id}.",
        "en": "There is no roundtrip {id}.",
    },
    "cli_cut_used_address": {
        "es": "La dirección {address} ya se ha usado: pide una nueva a tu cartera.",
        "en": "Address {address} was already used: ask your wallet for a new one.",
    },
    "cli_cut_reserved_address": {
        "es": "La dirección {address} ya es la de vuelta del roundtrip {id}: pide una "
        "nueva a tu cartera.",
        "en": "Address {address} is already the return address of roundtrip {id}: ask "
        "your wallet for a new one.",
    },
    "cli_cut_bad_address": {
        "es": "La dirección {address} no vale para esta red.",
        "en": "Address {address} is not valid for this network.",
    },
    "cli_cut_not_mine": {
        "es": "La dirección {address} no es de esta cartera (o queda más allá de las direcciones vigiladas).",
        "en": "Address {address} is not of this wallet (or lies beyond the watched addresses).",
    },
    "cli_cut_not_planned": {
        "es": "El roundtrip {id} ya envió algo: no se puede borrar.",
        "en": "Roundtrip {id} already sent something: it cannot be dropped.",
    },
    "cli_cut_bad_setting": {
        "es": "Valor no válido para {setting}.",
        "en": "Invalid value for {setting}.",
    },
    "cli_cut_created": {
        "es": "Roundtrip {id} ({kind}) creado; la vuelta irá a {address}. Envía cada moneda con «tgc roundtrip send».",
        "en": 'Roundtrip {id} ({kind}) created; the return goes to {address}. Send each coin with "tgc roundtrip send".',
    },
    "cli_cut_none": {"es": "No hay roundtrips.", "en": "There are no roundtrips."},
    "cli_cut_line": {
        "es": "Roundtrip {id} ({kind}): {state}.",
        "en": "Roundtrip {id} ({kind}): {state}.",
    },
    "cli_cut_address_line": {
        "es": "  dirección de vuelta: {address}",
        "en": "  return address: {address}",
    },
    "cli_cut_planned_line": {
        "es": "  por enviar: {coin} ({amount} sats)",
        "en": "  to send: {coin} ({amount} sats)",
    },
    "cli_cut_sent_line": {
        "es": "  salió {coin}: {paid} sats en {tx}{height}",
        "en": "  sent {coin}: {paid} sats in {tx}{height}",
    },
    "cli_cut_back_line": {
        "es": "  volvió {coins}: {amount} sats en {tx}{height}",
        "en": "  came back {coins}: {amount} sats in {tx}{height}",
    },
    "cli_cut_height": {"es": " (bloque {height})", "en": " (block {height})"},
    "cli_cut_unconfirmed": {"es": " (sin confirmar)", "en": " (unconfirmed)"},
    "cli_cut_plan_header": {
        "es": "Para pagar {amount} sats sin juntar grupos ni hermanas, envía {n} a un roundtrip con {kind}:",
        "en": "To pay {amount} sats without merging groups or sisters, send {n} on a roundtrip with {kind}:",
    },
    "cli_cut_plan_leg": {
        "es": "  {coin}: {amount} sats; minería {mining}, servicio {service}; vuelven unos {back}",
        "en": "  {coin}: {amount} sats; mining {mining}, service {service}; about {back} come back",
    },
    "cli_cut_plan_total": {
        "es": "Se envían {sent} sats, el roundtrip cuesta unos {cost} ({pct} %) y vuelven unos {back}. Cada moneda sola, entera y sin cambio, y separadas en el tiempo.",
        "en": "{sent} sats go out, the roundtrip costs about {cost} ({pct} %) and about {back} come back. Each coin alone, whole and without change, and apart in time.",
    },
    "cli_cut_plan_warning": {
        "es": "Aviso del plan: {text}",
        "en": "Warning of the plan: {text}",
    },
    "cli_cut_plan_none": {
        "es": "Ningún roundtrip de un solo grupo llega a {amount} sats con las monedas que se pueden enviar.",
        "en": "No roundtrip of a single group reaches {amount} sats with the coins that can be sent.",
    },
    "cli_cut_plan_not_needed": {
        "es": "No hace falta un roundtrip para pagar {amount} sats: hasta {best} sats se pueden pagar {what} con «tgc send». El plan que sigue es por si lo quieres hacer de todas formas.",
        "en": 'No roundtrip is needed to pay {amount} sats: up to {best} sats can be paid {what} with "tgc send". The plan below is in case you want one anyway.',
    },
    "cli_cut_plan_needed": {
        "es": "Motivo: quieres pagar {amount} sats y, sin un roundtrip, caben como mucho {best} {what}. Con él sí caben, por unos {cost} sats ({pct} %).",
        "en": "Why: you want to pay {amount} sats and, without a roundtrip, at most {best} can be paid {what}. With one it fits, for about {cost} sats ({pct} %).",
    },
    "cli_cut_plan_hint": {
        "es": "Un coinjoin cuesta casi lo mismo sea cual sea el importe; un roundtrip cobra un porcentaje. Las comisiones de serie son supuestos: cámbialas con «tgc roundtrip config».",
        "en": 'A coinjoin costs about the same whatever the amount; a roundtrip charges a percentage. The default fees are assumptions: change them with "tgc roundtrip config".',
    },
    "cli_cut_families": {
        "es": "Familias (rondas detrás de lo que tienes):",
        "en": "Families (rounds behind what you have):",
    },
    "cli_cut_family": {
        "es": "  {round}: {n}, {value} sats ({pct} % de lo que tienes)",
        "en": "  {round}: {n}, {value} sats ({pct} % of what you have)",
    },
    "cli_cut_psbt": {
        "es": "PSBT escrita en {path} (txid {txid}). Fírmala en tu cartera fría. Este archivo no va cifrado.",
        "en": "PSBT written to {path} (txid {txid}). Sign it in your cold wallet. This file is not encrypted.",
    },
    "cli_cut_sending": {
        "es": "Envía {coin} entera ({amount} sats) al roundtrip {id}:",
        "en": "Sends {coin} whole ({amount} sats) to roundtrip {id}:",
    },
    "cli_cut_blocked": {
        "es": "No se envía {coin} al roundtrip {id}.",
        "en": "{coin} is not sent to roundtrip {id}.",
    },
    "cli_cut_too_small": {
        "es": "{coin} no cubre la minería a ese feerate.",
        "en": "{coin} does not cover the mining fee at that feerate.",
    },
    "cli_cut_returned": {
        "es": "{coin} queda como vuelta del roundtrip {id}.",
        "en": "{coin} is now a return of roundtrip {id}.",
    },
    "cli_cut_dropped": {
        "es": "Roundtrip {id} borrado.",
        "en": "Roundtrip {id} dropped.",
    },
    "cli_cut_settings": {
        "es": "Ajustes de roundtrips: espera mínima {wait}; tolerancia de importe {tol} %; mínimo por moneda {min} sats; se ofrece un roundtrip {offer}; pago grande previsto: {planned}.",
        "en": "Roundtrip settings: minimum wait {wait}; amount tolerance {tol} %; minimum per coin {min} sats; a roundtrip is offered {offer}; planned large payment: {planned}.",
    },
    "cli_cut_none_planned": {"es": "ninguno", "en": "none"},
    "cli_cut_fees": {
        "es": "Comisión de cada tipo de roundtrip:",
        "en": "Fee of each kind of roundtrip:",
    },
    "cli_cut_fee_line": {
        "es": "  {kind}: {rate} % + {fixed} sats{default}",
        "en": "  {kind}: {rate} % + {fixed} sats{default}",
    },
    "cut_kind_fedimint": {"es": "Fedimint", "en": "Fedimint"},
    "cut_kind_cashu": {"es": "Cashu", "en": "Cashu"},
    "cut_kind_monero": {"es": "Monero", "en": "Monero"},
    "cut_kind_zcash": {"es": "Zcash", "en": "Zcash"},
    "cut_kind_other": {"es": "Otro", "en": "Other"},
    "cli_cut_default": {"es": " (de serie)", "en": " (default)"},
    "cli_send_cut_offer": {
        "es": "Un roundtrip lo liberaría (tgc roundtrip plan para ver otros tipos):",
        "en": "A roundtrip would free it (tgc roundtrip plan for other kinds):",
    },
    "cli_max_with_cut": {
        "es": "Con un roundtrip ({kind}) se podría pagar hasta {amount} sats sin juntar grupos (tgc roundtrip plan).",
        "en": "With a roundtrip ({kind}) up to {amount} sats could be paid without merging groups (tgc roundtrip plan).",
    },
    "cli_sync_cut": {
        "es": "- Roundtrip {id}: {text}",
        "en": "- Roundtrip {id}: {text}",
    },
    "cli_sync_planned": {
        "es": "- El pago grande previsto ({planned} sats) ya no cabe {what}: como mucho {best} sats. Con un roundtrip sí, por unos {cost} sats: tgc roundtrip plan {dir} --amount {sats} --feerate {feerate}",
        "en": "- The planned large payment ({planned} sats) no longer fits {what}: {best} sats at most. With a roundtrip it does, for about {cost} sats: tgc roundtrip plan {dir} --amount {sats} --feerate {feerate}",
    },
    "cli_sync_planned_no_cut": {
        "es": "- El pago grande previsto ({planned} sats) ya no cabe {what}, y tampoco con un roundtrip de un solo grupo.",
        "en": "- The planned large payment ({planned} sats) no longer fits {what}, nor with a roundtrip of a single group.",
    },
    "cli_planned_without_block": {"es": "sin bloqueo", "en": "without a block"},
    "cli_planned_without_serious": {
        "es": "sin aviso fuerte",
        "en": "without a strong warning",
    },
    "label_bad_cut": {
        "es": "{ref}: marca de roundtrip que no se puede usar ({detail}).",
        "en": "{ref}: a roundtrip tag that cannot be used ({detail}).",
    },
}
