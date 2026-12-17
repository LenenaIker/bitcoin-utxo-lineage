"""Labels of the desktop interface. Sentences about the coins come from the
core (``thegreycow.core``); these are only the names of the controls."""

from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "window_title": {
        "es": "TheGreyCow, demo: {title}",
        "en": "TheGreyCow, demo: {title}",
    },
    "menu_examples": {"es": "Abrir ejemplo", "en": "Open example"},
    "col_coin": {"es": "Moneda", "en": "Coin"},
    "col_amount": {"es": "Importe (sats)", "en": "Amount (sats)"},
    "col_group": {"es": "Origen", "en": "Origin"},
    "group_tip": {
        "es": "{origin}\nGrupo: {group}. El color de la celda es el grupo.",
        "en": "{origin}\nGroup: {group}. The cell's colour is the group.",
    },
    "col_chain": {"es": "Anonset\ncadena", "en": "Chain\nanonset"},
    "col_recipient": {"es": "Anonset\ndestinatario", "en": "Recipient\nanonset"},
    "col_rounds": {"es": "Rondas\nque faltan", "en": "Rounds\nleft"},
    "unlabelled": {"es": "sin etiquetar", "en": "unlabelled"},
    "genome_of": {"es": "Genoma de {coin}", "en": "Genome of {coin}"},
    "genome_none": {"es": "Genoma", "en": "Genome"},
    "tab_bench": {"es": "Banco de gasto", "en": "Spend bench"},
    "tab_selector": {"es": "Selector", "en": "Selector"},
    "tab_tree": {"es": "Árbol", "en": "Tree"},
    "legend": {
        "es": "Azul: depósito. Verde: salida mezclada. Rojo: cambio tóxico. "
        "Gris: otras. Línea discontinua: arista ciega (ronda); continua: "
        "transparente. La etiqueta de color (B1, B2...) es el bolsillo de una "
        "moneda sin gastar. Con varias monedas seleccionadas se dibujan juntas: "
        "un antepasado que comparten lleva borde granate y «\u00d7N», cuántas vienen "
        "de él. Al pasar el ratón por una moneda o pulsarla se resalta su camino "
        "hasta los depósitos (Esc lo quita). Rueda, pellizco o + y - para "
        "ampliar, 0 para verlo entero. Para moverte: arrastra, desliza dos dedos "
        "en el panel táctil o usa Mayús y las flechas. Pulsa una moneda para ver "
        "su genoma. Con el teclado: flechas para ir de una moneda a otra e Intro "
        "para ver su genoma.",
        "en": "Blue: deposit. Green: mixed output. Red: toxic change. Grey: other. "
        "Dashed line: blind edge (round); solid: transparent. The coloured tag "
        "(P1, P2...) is the pocket of an unspent coin. With several coins "
        "selected they are drawn together: an ancestor they share has a "
        'crimson outline and "\u00d7N", how many come from it. '
        "Hovering or clicking a coin lights its path to the deposits (Escape "
        "clears it). Wheel, pinch or + and - to zoom, 0 to see it all. To move: "
        "drag, slide two fingers on the touchpad or use Shift and the arrows. "
        "Click a coin to see its genome. With the keyboard: arrows to go from "
        "coin to coin and Enter to see its genome.",
    },
    "edit_deposit": {"es": "Depósito", "en": "Deposit"},
    "edit_round": {"es": "Ronda", "en": "Round"},
    "edit_payment": {"es": "Pago", "en": "Payment"},
    "edit_consolidation": {"es": "Consolidación", "en": "Consolidation"},
    "edit_undo": {"es": "Deshacer", "en": "Undo"},
    "edit_export": {"es": "Exportar a YAML", "en": "Export to YAML"},
    "edit_hint": {
        "es": "Supuestos: la ronda, el pago y la consolidación gastan las monedas "
        "elegidas en la lista. Nada se escribe en el archivo original.",
        "en": "Assumptions: the round, the payment and the consolidation spend the "
        "coins picked in the list. Nothing is written to the original file.",
    },
    "edit_done": {"es": "Añadido {tx}: {outputs}", "en": "Added {tx}: {outputs}"},
    "edit_failed": {"es": "No se puede: {error}", "en": "Cannot: {error}"},
    "edit_undone": {"es": "Deshecho.", "en": "Undone."},
    "edit_exported": {
        "es": "Exportado a {path}. Este archivo no va cifrado.",
        "en": "Exported to {path}. This file is not encrypted.",
    },
    "edited": {"es": "{title} (editada)", "en": "{title} (edited)"},
    "f_amount": {"es": "Importe (sats)", "en": "Amount (sats)"},
    "f_class": {"es": "Clase de origen", "en": "Origin class"},
    "f_provider": {"es": "Proveedor (opcional)", "en": "Provider (optional)"},
    "f_denomination": {"es": "Denominación (sats)", "en": "Denomination (sats)"},
    "f_own_outputs": {"es": "Salidas propias", "en": "Own outputs"},
    "f_k": {
        "es": "Salidas iguales en la ronda (k)",
        "en": "Equal outputs in the round (k)",
    },
    "f_foreign_inputs": {"es": "Entradas ajenas", "en": "Foreign inputs"},
    "f_remixed": {
        "es": "Ajenas que vuelven de la ronda anterior",
        "en": "Foreign ones back from the previous round",
    },
    "round_change": {
        "es": "Queda un cambio de {change} sats: sale de la ronda como cambio "
        "tóxico (una moneda más, ligada a tu entrada).",
        "en": "{change} sats are left as change: it leaves the round as toxic "
        "change (one more coin, linked to your input).",
    },
    "round_no_change": {
        "es": "Sin cambio: las entradas cubren justo las salidas y la comisión.",
        "en": "No change: the inputs cover exactly the outputs and the fee.",
    },
    "round_short": {
        "es": "Faltan {missing} sats: las entradas no cubren las salidas y la "
        "comisión.",
        "en": "{missing} sats short: the inputs do not cover the outputs and the fee.",
    },
    "f_fee": {"es": "Comisión (sats)", "en": "Fee (sats)"},
    "f_coordinator": {"es": "Coordinador (opcional)", "en": "Coordinator (optional)"},
    "f_address": {"es": "Dirección (opcional)", "en": "Address (optional)"},
    "tab_pockets": {"es": "Bolsillos", "en": "Pockets"},
    "tab_exclusions": {"es": "Exclusiones", "en": "Exclusions"},
    "tab_cuts": {"es": "Roundtrips", "en": "Roundtrips"},
    "cuts_about": {
        "es": "Un roundtrip saca monedas a un servicio que no deja enlazar la "
        "entrada con la salida (ecash, Monero, Zcash) y las trae de vuelta. "
        "Rompe el parentesco que remezclar no rompe, pero cobra un porcentaje: "
        "úsalo cuando un pago no sale sin juntar grupos o hermanas. Las monedas "
        "se envían con «tgc roundtrip send», una cada vez.",
        "en": "A roundtrip sends coins to a service that does not let anyone "
        "link what goes in with what comes out (ecash, Monero, Zcash) and "
        "brings them back. It breaks the kinship remixing does not, but "
        "charges a percentage: use it when a payment cannot go out without "
        'merging groups or sisters. Coins are sent with "tgc roundtrip send", '
        "one at a time.",
    },
    "cuts_plan": {"es": "Planificar un roundtrip", "en": "Plan a roundtrip"},
    "cuts_reco_title": {"es": "Recomendados", "en": "Advised"},
    "cuts_track_title": {"es": "En curso y vueltos", "en": "Open and returned"},
    "cuts_try_title": {"es": "Probar otro importe", "en": "Try another amount"},
    "cuts_reco_unset": {
        "es": "No hay un pago grande previsto. Ponlo con «tgc roundtrip "
        "config --planned SATS» y aquí saldrá qué enviar si deja de caber.",
        "en": 'No planned large payment. Set it with "tgc roundtrip '
        'config --planned SATS" and what to send will show here when it no '
        "longer fits.",
    },
    "cuts_reco_fits": {
        "es": "El pago grande previsto ({planned} sats) cabe sin roundtrip: hasta "
        "{best} sats se pueden pagar {what}. No hace falta enviar nada.",
        "en": "The planned large payment ({planned} sats) fits without a roundtrip: "
        "up to {best} sats can be paid {what}. Nothing needs sending.",
    },
    "cuts_reco_needed": {
        "es": "El pago grande previsto ({planned} sats) no cabe {what}: como "
        "mucho {best} sats (a {feerate} sat/vB, el de largo plazo).",
        "en": "The planned large payment ({planned} sats) does not fit {what}: "
        "{best} sats at most (at {feerate} sat/vB, the long-term rate).",
    },
    "cuts_reco_cost": {
        "es": "Con un roundtrip sí cabe, por unos {cost} sats. Hazlo con "
        "tiempo, que es lo que lo hace fuerte.",
        "en": "With a roundtrip it fits, for about {cost} sats. Do it "
        "ahead of time, which is what makes it strong.",
    },
    "selector_cut_title": {
        "es": "Roundtrip {n}: grupo {group} ({verdict})",
        "en": "Roundtrip {n}: {group} group ({verdict})",
    },
    "selector_cut_offer": {
        "es": "Con un roundtrip sí se podría: las opciones de roundtrip van al "
        "final. Haz clic en una para seleccionar sus monedas; en la pestaña "
        "Roundtrips puedes probar otros servicios.",
        "en": "A roundtrip would free it: the roundtrip options come last. Click "
        "one to select its coins; the Roundtrips tab tries other services.",
    },
    "cuts_option_title": {
        "es": "Opción {n}: grupo {group} ({verdict})",
        "en": "Option {n}: {group} group ({verdict})",
    },
    "cuts_plan_hint": {
        "es": "Haz clic para seleccionar en la lista las monedas que enviar.",
        "en": "Click to select in the list the coins to send.",
    },
    "cuts_card_hint": {
        "es": "Haz clic para seleccionar en la lista lo que falta por enviar "
        "y lo que volvió.",
        "en": "Click to select in the list what is left to send and what came back.",
    },
    "cuts_amount": {"es": "Pago que liberar", "en": "Payment to free"},
    "cuts_kind": {"es": "Servicio", "en": "Service"},
    "excl_group": {"es": "Grupo de la ronda", "en": "Round's group"},
    "excl_group_auto": {
        "es": "Automático (el más sensible con algo sin madurar)",
        "en": "Automatic (the most sensitive with something left to mature)",
    },
    "excl_wallet": {"es": "Cartera en Wasabi", "en": "Wasabi wallet"},
    "excl_wallet_hint": {
        "es": "nombre de la cartera, para las llamadas RPC",
        "en": "wallet name, for the RPC calls",
    },
    "excl_about": {
        "es": "Antes de la próxima ronda, excluye en Wasabi estas monedas (botón "
        '"Exclude from coinjoin" o las llamadas RPC). En rojo, obligatorias; en '
        "amarillo, recomendadas. TheGreyCow no se conecta a Wasabi: tú decides y "
        "ejecutas.",
        "en": 'Before the next round, exclude these coins in Wasabi (the "Exclude '
        'from coinjoin" button or the RPC calls). Red: required; yellow: '
        "advised. TheGreyCow does not connect to Wasabi: you decide and run them.",
    },
    "excl_col_label": {"es": "Etiqueta", "en": "Label"},
    "excl_col_rule": {"es": "Regla", "en": "Rule"},
    "excl_col_reason": {"es": "Motivo", "en": "Reason"},
    "excl_soft": {"es": "recomendada", "en": "advised"},
    "excl_copy": {
        "es": "Copiar las llamadas que excluyen estas monedas",
        "en": "Copy the calls that exclude these coins",
    },
    "excl_select_keep": {
        "es": "Marcar en la lista las que entran en la ronda",
        "en": "Mark in the list the ones that go into the round",
    },
    "excl_copied_one": {
        "es": "Copiada 1 llamada: excluye en Wasabi la moneda de la tabla.",
        "en": "Copied 1 call: it excludes in Wasabi the coin of the table.",
    },
    "excl_copied": {
        "es": "Copiadas {n} llamadas: excluyen en Wasabi las {n} monedas de la tabla.",
        "en": "Copied {n} calls: they exclude in Wasabi the {n} coins of the table.",
    },
    "col_pocket": {"es": "Bolsillo", "en": "Pocket"},
    "col_skip": {"es": "No usar en\nel Selector", "en": "Not in\nthe Selector"},
    "skip_tip": {
        "es": "Marcada: el Selector no la propone. El banco, los Bolsillos y los "
        "Máximos la siguen viendo. Se olvida al cerrar la ventana.",
        "en": "Ticked: the Selector does not propose it. The bench, the Pockets "
        "and the Maximums still see it. Forgotten when the window closes.",
    },
    "pocket_badge": {"es": "B{n}", "en": "P{n}"},
    "pockets_about": {
        "es": "Un bolsillo es un grupo de monedas que se pueden gastar juntas sin "
        "bloqueo. Que no bloquee no quiere decir que salga barato: mira el "
        "veredicto y los bits de cada uno. Cada bolsillo tiene su color en la "
        "lista y en el árbol. Pulsa uno para seleccionar sus monedas.",
        "en": "A pocket is a group of coins that can be spent together without a "
        "block. No block does not mean cheap: look at each one's verdict and "
        "bits. Each pocket has its colour in the list and in the tree. Click "
        "one to select its coins.",
    },
    "pocket_hint": {
        "es": "Pulsa para seleccionar las monedas de este bolsillo en la lista.",
        "en": "Click to select this pocket's coins in the list.",
    },
    "pocket_selected": {
        "es": "Seleccionadas en la lista las monedas del bolsillo: {coins}.",
        "en": "Selected in the list the coins of the pocket: {coins}.",
    },
    "pockets_none": {
        "es": "No hay ninguna moneda gastable: no hay bolsillos.",
        "en": "No coin can be spent: there are no pockets.",
    },
    "strip_title": {
        "es": "{profile}, a {feerate} sat/vB.",
        "en": "{profile}, at {feerate} sat/vB.",
    },
    "strip_tip": {
        "es": "Importes en sats; los de una transacción ya restan la comisión. "
        "Entre paréntesis, cuántas monedas usa cada uno. Pulsa una cifra para "
        "seleccionar sus monedas en la lista; deja el ratón encima para ver el "
        "veredicto y sus motivos. Lo gastable no cabe siempre en una "
        "transacción: no se pueden juntar grupos distintos y hay un límite de "
        "entradas por perfil.",
        "en": "Amounts in sats; the one-transaction ones already take off the "
        "fee. In brackets, how many coins each one uses. Click a figure to "
        "select its coins in the list; hover over it to see the verdict and its "
        "reasons. What is spendable does not always fit in one transaction: "
        "different groups cannot be joined and each profile has a limit of "
        "inputs.",
    },
    "strip_total": {"es": "Saldo", "en": "Balance"},
    "strip_spendable": {"es": "Gastable", "en": "Spendable"},
    "strip_no_block": {"es": "Sin bloqueo", "en": "No block"},
    "strip_no_serious": {"es": "Sin aviso grave", "en": "No serious warning"},
    "strip_no_warning": {"es": "Sin aviso", "en": "No warning"},
    "max_total": {"es": "Saldo total", "en": "Total balance"},
    "max_spendable": {
        "es": "Gastable en varias transacciones",
        "en": "Spendable in several transactions",
    },
    "max_no_block": {
        "es": "En una transacción, sin bloqueo",
        "en": "In one transaction, without a block",
    },
    "max_no_serious": {
        "es": "En una transacción, sin aviso grave",
        "en": "In one transaction, without a serious warning",
    },
    "max_no_warning": {
        "es": "En una transacción, sin ningún aviso",
        "en": "In one transaction, without any warning",
    },
    "max_total_tip": {
        "es": "Todas las monedas de la cartera.",
        "en": "Every coin of the wallet.",
    },
    "max_spendable_tip": {
        "es": "Todas menos las que bloquean solas: {coins}.",
        "en": "All but the coins that block alone: {coins}.",
    },
    "max_none_left_out": {"es": "ninguna", "en": "none"},
    "max_nothing_tip": {
        "es": "No hay ninguna combinación que lo cumpla.",
        "en": "No combination meets it.",
    },
    "max_answer_tip": {
        "es": "Monedas: {coins}. Comisión {fee} sats. Veredicto: {verdict}.",
        "en": "Coins: {coins}. Fee {fee} sats. Verdict: {verdict}.",
    },
    "max_unconfirmed": {
        "es": "Incluye monedas sin confirmar: {coins}.",
        "en": "Includes unconfirmed coins: {coins}.",
    },
    "max_selected": {
        "es": "Seleccionadas en la lista: {coins}.",
        "en": "Selected in the list: {coins}.",
    },
    "header_nothing": {"es": "nada", "en": "nothing"},
    "pick_coin": {
        "es": "Elige una moneda en la lista para ver su genoma.",
        "en": "Pick a coin in the list to see its genome.",
    },
    "pick_coins": {
        "es": "Elige una o varias monedas en la lista (Ctrl o Mayús para varias).",
        "en": "Pick one or more coins in the list (Ctrl or Shift for several).",
    },
    "destination": {"es": "Destino", "en": "Destination"},
    "destination_demo": {
        "es": "Opcional: el Banco de gasto y el Selector lo tienen en cuenta",
        "en": "Optional: the Spend bench and the Selector take it into account",
    },
    "destination_wallet": {
        "es": "Necesario para escribir la PSBT; el Banco de gasto y el Selector "
        "lo tienen en cuenta",
        "en": "Needed to write the PSBT; the Spend bench and the Selector take "
        "it into account",
    },
    "height": {"es": "Altura (0: la de la cartera)", "en": "Height (0: the wallet's)"},
    "amount": {"es": "Importe (sats)", "en": "Amount (sats)"},
    "feerate": {"es": "Comisión (sat/vB)", "en": "Fee rate (sat/vB)"},
    "search": {"es": "Buscar combinaciones", "en": "Find combinations"},
    "no_psbt": {
        "es": "La demo no construye PSBT: solo muestra las combinaciones.",
        "en": "The demo builds no PSBT: it only shows the combinations.",
    },
    "option_title": {
        "es": "Opción {n} · {verdict}",
        "en": "Option {n} · {verdict}",
    },
    "option_coins": {
        "es": "Monedas ({count}): {coins}",
        "en": "Coins ({count}): {coins}",
    },
    "option_hint": {
        "es": "Pulsa para seleccionar estas monedas en la lista.",
        "en": "Click to select these coins in the list.",
    },
    "wallet_title": {
        "es": "TheGreyCow, cartera {name}",
        "en": "TheGreyCow, wallet {name}",
    },
    "wallet_hint": {
        "es": "Cartera real de solo lectura: la app no ve claves, no firma y no "
        "difunde. Lo que escribe datos pide confirmación.",
        "en": "Real watch-only wallet: the app sees no keys, does not sign and "
        "does not broadcast. Whatever writes data asks first.",
    },
    "act_sync": {"es": "Sincronizar", "en": "Sync"},
    "act_label": {"es": "Etiquetar depósito", "en": "Label deposit"},
    "act_candidates": {"es": "Candidatas a coinjoin", "en": "Coinjoin candidates"},
    "act_import": {"es": "Importar BIP-329", "en": "Import BIP-329"},
    "act_reveal": {"es": "Marcar como reveladas…", "en": "Mark as revealed…"},
    "act_revelations": {"es": "Revelaciones", "en": "Revelations"},
    "act_reveal_file": {"es": "Cargar archivo…", "en": "Load a file…"},
    "act_reveal_drop": {"es": "Deshacer la revelación", "en": "Undo the revelation"},
    "reveal_about": {
        "es": "Marca las monedas o direcciones que otros saben que son tuyas: "
        "una filtración de datos, una factura publicada, una dirección que "
        "enseñaste. Pega direcciones, txid:vout o txid (una por línea), o carga "
        "un CSV: de cada fila se toma la primera referencia. Lo que no es de tu "
        "cartera se descarta sin guardarlo.",
        "en": "Mark the coins or addresses others know are yours: a data leak, "
        "a published invoice, an address you showed. Paste addresses, txid:vout "
        "or txid (one per line), or load a CSV: the first reference of each row "
        "is taken. What is not of your wallet is dropped without keeping it.",
    },
    "reveal_placeholder": {
        "es": "Una dirección, txid:vout o txid por línea",
        "en": "One address, txid:vout or txid per line",
    },
    "f_reveal_name": {"es": "Nombre", "en": "Name"},
    "col_reveal": {"es": "Revelación", "en": "Revelation"},
    "col_refs": {"es": "Referencias", "en": "References"},
    "col_coins": {"es": "Monedas", "en": "Coins"},
    "col_unspent": {"es": "Sin gastar", "en": "Unspent"},
    "confirm_reveal": {
        "es": "¿Añadir a la revelación {name}? Nuevas: {added}. Ya estaban: "
        "{already}. No son de tu cartera (no se guardan): {foreign}. Filas sin "
        "referencia: {malformed}. Las monedas reveladas no se podrán juntar con "
        "las privadas.",
        "en": "Add to revelation {name}? New: {added}. Already there: {already}. "
        "Not of your wallet (not kept): {foreign}. Rows without a reference: "
        "{malformed}. Revealed coins will not be joined with private ones.",
    },
    "confirm_reveal_drop": {
        "es": "¿Deshacer la revelación {name}? Solo hazlo si fue un error: si esos "
        "datos se filtraron de verdad, siguen filtrados.",
        "en": "Undo revelation {name}? Only if it was a mistake: if that data "
        "really leaked, it still has.",
    },
    "act_export": {"es": "Exportar BIP-329", "en": "Export BIP-329"},
    "act_psbt": {
        "es": "Escribir la PSBT de la opción elegida",
        "en": "Write the PSBT of the chosen option",
    },
    "act_psbt_max": {
        "es": "Escribir la PSBT del máximo",
        "en": "Write the PSBT of the maximum",
    },
    "psbt_no_max": {
        "es": "No se puede enviar nada sin un aviso grave con el perfil {profile}.",
        "en": "Nothing can be sent without a serious warning with the {profile} "
        "profile.",
    },
    "confirm_psbt_max": {
        "es": "¿Escribir en {path} la PSBT del máximo sin aviso grave: {amount} "
        "sats a {to} con {n} monedas, sin cambio? Sus avisos quedan registrados "
        "como aceptados.",
        "en": "Write to {path} the PSBT of the maximum without a serious warning: "
        "{amount} sats to {to} with {n} coins, no change? Its warnings are "
        "recorded as accepted.",
    },
    "psbt_max_written": {
        "es": "PSBT del máximo escrita en {path}: {amount} sats (txid {txid}). "
        "Fírmala en tu cartera. Este archivo no va cifrado.",
        "en": "PSBT of the maximum written to {path}: {amount} sats (txid {txid}). "
        "Sign it with your wallet. This file is not encrypted.",
    },
    "act_confirm": {"es": "Confirmar coinjoin", "en": "Confirm coinjoin"},
    "act_reject": {"es": "No es coinjoin", "en": "Not a coinjoin"},
    "act_close": {"es": "Cerrar", "en": "Close"},
    "psbt_hint": {
        "es": "Pulsa una opción para elegirla (sin pulsar, la primera). La PSBT "
        "sale sin firmar a un archivo: fírmala con tu cartera.",
        "en": "Click an option to choose it (none clicked: the first). The PSBT "
        "goes unsigned to a file: sign it with your wallet.",
    },
    "psbt_no_destination": {
        "es": "Falta el destino para escribir la PSBT.",
        "en": "The PSBT needs a destination.",
    },
    "psbt_option_gone": {
        "es": "La opción elegida ya no sale con estos datos: vuelve a elegir una.",
        "en": "The chosen option no longer comes up with these fields: choose "
        "one again.",
    },
    "psbt_no_option": {
        "es": "No hay ninguna combinación para este pago.",
        "en": "There is no combination for this payment.",
    },
    "confirm_title": {"es": "Confirmar", "en": "Confirm"},
    "confirm_label": {
        "es": "¿Etiquetar {ref} como {tag}? Se guarda en el directorio de datos.",
        "en": "Label {ref} as {tag}? It is saved in the data directory.",
    },
    "confirm_import": {
        "es": "¿Importar las etiquetas de {path}? Se guardan en el directorio de "
        "datos.",
        "en": "Import the labels of {path}? They are saved in the data directory.",
    },
    "confirm_candidate": {
        "es": "¿Marcar {txid} como {status}? Se guarda y la cartera se recalcula.",
        "en": "Mark {txid} as {status}? It is saved and the wallet is recomputed.",
    },
    "confirm_psbt": {
        "es": "¿Escribir en {path} la PSBT de la opción {n}: {amount} sats a {to}? "
        "Sus avisos quedan registrados como aceptados.",
        "en": "Write to {path} the PSBT of option {n}: {amount} sats to {to}? "
        "Its warnings are recorded as accepted.",
    },
    "pending_candidates": {
        "es": "Candidatas a coinjoin por confirmar o rechazar: {n} (Candidatas a "
        "coinjoin).",
        "en": "Coinjoin candidates to confirm or reject: {n} (Coinjoin candidates).",
    },
    "pending_note": {
        "es": "Nota: {txid} tiene forma de coinjoin y está sin confirmar. De ella "
        "descienden: {coins}. Mientras no la confirmes, se trata como una "
        "transacción normal (lo más pesimista) y el veredicto puede cambiar. "
        "Decídelo en Candidatas a coinjoin.",
        "en": "Note: {txid} looks like a coinjoin and is not confirmed yet. These "
        "coins descend from it: {coins}. Until you confirm it, it counts as a "
        "normal transaction (the most pessimistic reading) and the verdict may "
        "change. Decide it in Coinjoin candidates.",
    },
    "syncing": {"es": "Sincronizando...", "en": "Syncing..."},
    "synced_at": {
        "es": "Sincronizada hasta el bloque {tip}",
        "en": "Synced up to block {tip}",
    },
    "sync_failed": {
        "es": "No se pudo sincronizar: {error}",
        "en": "Could not sync: {error}",
    },
    "new_candidates": {
        "es": "Candidatas a coinjoin nuevas: {n}.",
        "en": "New coinjoin candidates: {n}.",
    },
    "imported": {
        "es": "Etiquetas importadas. Monedas con origen nuevo: {n}.",
        "en": "Labels imported. Coins with a new origin: {n}.",
    },
    "import_kept": {
        "es": "Etiquetas de monedas que aún no están en la cartera: {n}. Quedan "
        "guardadas y se aplicarán al sincronizar.",
        "en": "Labels of coins not in the wallet yet: {n}. They are kept and "
        "will apply when you sync.",
    },
    "with_warnings": {"es": "Avisos: {n}.", "en": "Warnings: {n}."},
    "import_suggested": {
        "es": "Tus palabras no dicen la clase, pero sirven de pista: hay "
        "sugerencias para {n} monedas en Etiquetar depósito.",
        "en": "Your words do not give the class, but they are a hint: there are "
        "suggestions for {n} coins in Label deposit.",
    },
    "unlabelled_note": {
        "es": "Depósitos sin etiquetar: {n}. No se pueden gastar hasta "
        "etiquetarlos (Etiquetar depósito).",
        "en": "Unlabelled deposits: {n}. They cannot be spent until labelled "
        "(Label deposit).",
    },
    "suggestions_title": {
        "es": "Sugerencias (pulsa una para rellenar la clase; después, Aceptar):",
        "en": "Suggestions (click one to fill in the class; then, OK):",
    },
    "suggestions_none": {
        "es": "Sin sugerencias para esta: elige la clase a mano.",
        "en": "No suggestions for this one: choose the class by hand.",
    },
    "suggestion_use": {"es": "Usar {tag}", "en": "Use {tag}"},
    "f_ref": {"es": "Depósito o moneda", "en": "Deposit or coin"},
    "label_note": {
        "es": "Un txid etiqueta todas las salidas propias del depósito. La "
        "etiqueta se añade a la de BIP-329 sin borrar tus palabras.",
        "en": "A txid labels every own output of the deposit. The tag is added "
        "to the BIP-329 label, keeping your words.",
    },
    "col_txid": {"es": "Transacción", "en": "Transaction"},
    "col_status": {"es": "Estado", "en": "Status"},
    "col_own": {"es": "Entradas propias", "en": "Own inputs"},
    "col_foreign": {"es": "Entradas ajenas", "en": "Foreign inputs"},
    "col_k": {"es": "Salidas iguales", "en": "Equal outputs"},
    "f_summary": {
        "es": "Incluir el resumen del genoma",
        "en": "Include the genome summary",
    },
    "init_title": {
        "es": "Crear el directorio de datos {path}",
        "en": "Create the data directory {path}",
    },
    "init_note": {
        "es": "Descriptores públicos de dos caminos (.../<0;1>/*), uno por línea. "
        "Puedes pegar entero lo que exporta Sparrow (Settings, Export..., Output "
        "Descriptor): se queda con el de dos caminos.",
        "en": "Public two-path descriptors (.../<0;1>/*), one per line. You can "
        "paste all that Sparrow exports (Settings, Export..., Output "
        "Descriptor): the two-path one is kept.",
    },
    "init_private": {
        "es": "Se rechaza cualquier clave privada: la app solo ve claves públicas.",
        "en": "Any private key is refused: the app only sees public keys.",
    },
    "tab_descriptors": {"es": "Descriptores", "en": "Descriptors"},
    "tab_keys": {"es": "Huella y xpub", "en": "Fingerprint and xpubs"},
    "f_wallet": {"es": "Cartera", "en": "Wallet"},
    "wallet_standard": {
        "es": "Estándar (BIP84 y BIP86)",
        "en": "Standard (BIP84 and BIP86)",
    },
    "wallet_wasabi": {"es": "Wasabi", "en": "Wasabi"},
    "f_fingerprint": {"es": "Huella maestra", "en": "Master fingerprint"},
    "f_xpub_segwit": {"es": "xpub de SegWit", "en": "SegWit xpub"},
    "f_xpub_taproot": {"es": "xpub de Taproot", "en": "Taproot xpub"},
    "f_path": {"es": "Ruta", "en": "Path"},
    "f_preview": {"es": "Descriptores que se guardan", "en": "Descriptors to store"},
    "init_left_out": {
        "es": "Se dejan fuera {n} descriptores de un solo camino: el de dos "
        "caminos ya los incluye.",
        "en": "{n} single-path descriptors are left out: the two-path one "
        "already has them.",
    },
    "keys_note": {
        "es": "En Wasabi están en Wallet Info: Extended Master Fingerprint y "
        "Extended Account Public Key (SegWit y Taproot). Deja vacío el xpub de "
        "una cuenta que no tengas. La ruta sale de la cartera elegida; cámbiala "
        "solo si sabes que tu cartera usa otra.",
        "en": "In Wasabi they are in Wallet Info: Extended Master Fingerprint and "
        "Extended Account Public Key (SegWit and Taproot). Leave the xpub of an "
        "account you do not have empty. The path comes from the chosen wallet; "
        "change it only if you know your wallet uses another.",
    },
    "init_failed": {"es": "No se pudo crear", "en": "Could not create"},
    "f_password": {"es": "Contraseña", "en": "Password"},
    "f_password_repeat": {"es": "Repítela", "en": "Repeat it"},
    "password_note": {
        "es": "Cifra los datos de TheGreyCow en este ordenador; no firma nada. "
        "Se puede dejar vacía: el directorio va cifrado igual, pero "
        "cualquiera que lo copie lo lee. Puedes ponerla después.",
        "en": "It encrypts TheGreyCow's data on this computer; it signs "
        "nothing. It may be empty: the directory is still encrypted, but "
        "anyone who copies it reads it. You can set one later.",
    },
    "password_mismatch": {
        "es": "Las dos contraseñas no coinciden.",
        "en": "The two passwords do not match.",
    },
    "password_title": {"es": "Contraseña", "en": "Password"},
    "password_label": {
        "es": "Contraseña de {path}:",
        "en": "Password of {path}:",
    },
    "new_password_title": {"es": "Contraseña nueva", "en": "New password"},
    "no_password": {
        "es": "Sin contraseña, cualquiera que copie este directorio lo lee. "
        "Puedes ponerla después en el menú Cartera, Cambiar contraseña.",
        "en": "Without a password, anyone who copies this directory reads it. "
        "You can set one later in the Wallet menu, Change password.",
    },
    "plain_title": {"es": "Directorio sin cifrar", "en": "Directory not encrypted"},
    "plain_store": {
        "es": "{path} es de una versión anterior y no está cifrado. "
        "Cífralo en el menú Cartera, Cifrar el directorio.",
        "en": "{path} is from an earlier version and is not encrypted. "
        "Encrypt it in the Wallet menu, Encrypt the directory.",
    },
    "act_password": {"es": "Cambiar contraseña", "en": "Change password"},
    "act_encrypt": {"es": "Cifrar el directorio", "en": "Encrypt the directory"},
    "password_changed": {"es": "Contraseña cambiada.", "en": "Password changed."},
    "encrypt_confirm": {
        "es": "Copia cifrada hecha y comprobada tabla a tabla. ¿Borrar estos "
        "archivos sin cifrar y usar la copia?\n{files}",
        "en": "Encrypted copy made and checked table by table. Delete these "
        "plain files and use the copy?\n{files}",
    },
    "encrypt_kept": {
        "es": "No se ha borrado nada: el directorio sigue sin cifrar.",
        "en": "Nothing was deleted: the directory is still not encrypted.",
    },
    "encrypt_done": {
        "es": "Directorio cifrado. La próxima sincronización vuelve a leer la "
        "cadena entera, como siempre. Lo borrado puede seguir siendo "
        "recuperable en el disco hasta que se sobrescriba.",
        "en": "Directory encrypted. The next sync reads the whole chain again, "
        "as always. What was deleted may stay recoverable on the disk until "
        "it is overwritten.",
    },
    "f_descriptors": {"es": "Descriptores", "en": "Descriptors"},
    "f_network": {"es": "Red", "en": "Network"},
    "f_electrum": {"es": "Servidor Electrum", "en": "Electrum server"},
    "f_source": {"es": "Lectura de la cadena", "en": "Chain source"},
    "source_cbf": {
        "es": "Filtros compactos (recomendado)",
        "en": "Compact block filters (recommended)",
    },
    "source_electrum": {"es": "Servidor Electrum", "en": "Electrum server"},
    "f_peers": {"es": "Nodos (opcional)", "en": "Nodes (optional)"},
    "f_birthday": {"es": "Bloque de partida", "en": "Starting block"},
    "birthday_none": {
        "es": "Desde la activación de SegWit o Taproot",
        "en": "From the SegWit or Taproot activation",
    },
    "source_cbf_note": {
        "es": "Los nodos dan los filtros de cada bloque y la cartera baja solo "
        "los bloques que le tocan: nadie ve tus direcciones. Lo que no se ha "
        "confirmado todavía no se ve. Nodos: direcciones IP separadas por "
        "espacios (vacío: los que dan las semillas DNS). El bloque de partida "
        "acorta la primera sincronización en mainnet; pon uno anterior a tu "
        "primera transacción.",
        "en": "Nodes give the filters of each block and the wallet downloads "
        "only its own blocks: nobody sees your addresses. What is not "
        "confirmed yet is not seen. Nodes: IP addresses separated by spaces "
        "(empty: the ones the DNS seeds give). The starting block shortens the "
        "first sync on mainnet; give one before your first transaction.",
    },
    "source_electrum_note": {
        "es": "El servidor Electrum ve todas tus direcciones. Usa uno propio, "
        "en esta máquina o en tu red local.",
        "en": "The Electrum server sees all your addresses. Use your own, on "
        "this machine or on your local network.",
    },
    "f_stop_gap": {"es": "Margen de direcciones", "en": "Stop gap"},
    "f_proxy": {"es": "Proxy SOCKS5", "en": "SOCKS5 proxy"},
    "proxy_note": {
        "es": "auto: Tor en 127.0.0.1:9050 o 9150 si responde (no se arranca "
        "Tor). none: sin proxy. IP:PUERTO: ese proxy para todo. Lo de esta "
        "máquina y la red local va directo con auto.",
        "en": "auto: Tor on 127.0.0.1:9050 or 9150 when it answers (Tor is not "
        "started). none: no proxy. IP:PORT: that proxy for everything. This "
        "machine and the local network go direct with auto.",
    },
    "f_clearnet": {"es": "Electrum sin Tor", "en": "Electrum without Tor"},
    "f_clearnet_box": {
        "es": "Permitir un servidor remoto sin Tor (ve tu IP y tus direcciones)",
        "en": "Allow a remote server without Tor (it sees your IP and addresses)",
    },
    "set_err_proxy": {
        "es": "Proxy {proxy!r} no válido: pon auto, none o IP:PUERTO.",
        "en": "invalid proxy {proxy!r}: give auto, none or IP:PORT",
    },
    # Settings window
    # Menus and toolbar
    "menu_wallet": {"es": "&Cartera", "en": "&Wallet"},
    "menu_coins": {"es": "&Monedas", "en": "&Coins"},
    "menu_edit": {"es": "&Supuestos", "en": "&Assumptions"},
    "menu_help": {"es": "A&yuda", "en": "&Help"},
    "act_quit": {"es": "Salir", "en": "Quit"},
    "act_about": {"es": "Acerca de TheGreyCow", "en": "About TheGreyCow"},
    "act_about_qt": {"es": "Acerca de Qt", "en": "About Qt"},
    "about_text": {
        "es": "TheGreyCow {version}\n\nCartera Bitcoin de solo lectura: asigna una "
        "genética a cada moneda para no juntar las que no deben ir juntas. No ve "
        "claves, no firma y no difunde.\n\nLicencia Apache-2.0. La interfaz usa "
        "Qt (PySide6) bajo LGPL-3.0: los detalles están en Acerca de Qt.",
        "en": "TheGreyCow {version}\n\nWatch-only Bitcoin wallet: it gives each "
        "coin a genome so that coins that should not go together are not joined. "
        "It sees no keys, does not sign and does not broadcast.\n\nApache-2.0 "
        "licence. The interface uses Qt (PySide6) under LGPL-3.0: see About Qt.",
    },
    "notice_close": {"es": "Cerrar el aviso", "en": "Close the notice"},
    "act_settings": {"es": "Ajustes de la cartera...", "en": "Wallet settings..."},
    "settings_title": {"es": "Ajustes", "en": "Settings"},
    "set_tab_profile": {"es": "Perfil", "en": "Profile"},
    "set_tab_r1": {"es": "R1", "en": "R1"},
    "set_tab_groups": {"es": "Grupos", "en": "Groups"},
    "set_tab_fees": {"es": "Comisiones", "en": "Fees"},
    "set_tab_network": {"es": "Red y Wasabi", "en": "Network and Wasabi"},
    "set_tab_model": {"es": "Modelo", "en": "Model"},
    "set_tab_mix": {"es": "Mezclas", "en": "Mixing"},
    "set_mix_about": {
        "es": "Qué orígenes se pueden gastar juntos. Libre: no cuesta nada, solo "
        "una línea de información. Con coste: lo que dice el modelo. Bloqueo: no "
        "se deja. Los grupos son los de la pestaña Grupos: identificado (KYC, "
        "ID, UNK), rastro financiero (P2P-trace) y sin rastro (F2F y minería). "
        "Deshacer una mezcla se sigue cobrando siempre.",
        "en": "Which origins can be spent together. Free: it costs nothing, just "
        "a line of information. At a cost: what the model says. Block: not "
        "allowed. The groups are those of the Groups tab: identified (KYC, ID, "
        "UNK), financial trail (P2P-trace) and untraced (F2F and mining). "
        "Undoing a mix is always charged.",
    },
    "pref_mix_identified": {
        "es": "Identificado con identificado",
        "en": "Identified with identified",
    },
    "pref_mix_trail": {
        "es": "Rastro financiero con rastro financiero",
        "en": "Financial trail with financial trail",
    },
    "pref_mix_untraced": {
        "es": "Sin rastro con sin rastro",
        "en": "Untraced with untraced",
    },
    "pref_mix_trail_untraced": {
        "es": "Rastro financiero con sin rastro",
        "en": "Financial trail with untraced",
    },
    "set_mix_fixed": {
        "es": "Identificado con otro grupo",
        "en": "Identified with another group",
    },
    "set_mix_fixed_value": {
        "es": "Bloqueo (R1, solo en su pestaña)",
        "en": "Block (R1, only in its tab)",
    },
    "set_sisters_about": {
        "es": "Hermanas de coinjoin: monedas que salieron de la misma ronda, o "
        "que vienen de la misma moneda por rondas distintas. Remezclarlas por "
        "separado no las libera: lo que funciona es gastarlas en pagos distintos.",
        "en": "Coinjoin sisters: coins that came out of the same round, or that "
        "come from the same coin through different rounds. Remixing them "
        "separately does not free them: what works is spending them in "
        "separate payments.",
    },
    "pref_sisters": {
        "es": "Juntar hermanas (R4 y R8)",
        "en": "Merging sisters (R4 and R8)",
    },
    "sisters_warn": {"es": "Aviso fuerte", "en": "Strong warning"},
    "sisters_block": {"es": "Bloqueo", "en": "Block"},
    "mix_free": {"es": "Libre", "en": "Free"},
    "mix_cost": {"es": "Con coste", "en": "At a cost"},
    "mix_block": {"es": "Bloqueo", "en": "Block"},
    "set_mix_warning": {
        "es": "Cuidado: ahora se pueden gastar juntas monedas con rastro bancario "
        "y monedas sin rastro. Si lo haces, el efectivo queda atado a tu rastro "
        "bancario para siempre.",
        "en": "Careful: coins with a bank trail and untraced coins can now be "
        "spent together. If you do, the cash stays tied to your bank trail for "
        "good.",
    },
    "set_profile_about": {
        "es": "Elige un perfil. Si cambias un ajuste, te quedas con ese perfil "
        "más tus cambios, y ningún botón queda marcado.",
        "en": "Pick a profile. If you change a setting, you keep that profile "
        "plus your changes, and no button stays selected.",
    },
    "set_profile_state": {
        "es": "Perfil: {name}.",
        "en": "Profile: {name}.",
    },
    "set_profile_state_changed": {
        "es": "Perfil: {name}, con {n} cambios.",
        "en": "Profile: {name}, with {n} changes.",
    },
    "set_profile_state_one": {
        "es": "Perfil: {name}, con 1 cambio.",
        "en": "Profile: {name}, with 1 change.",
    },
    "set_err_thresholds": {
        "es": "el umbral de solo información ({info} bits) no puede pasar del "
        "de aviso fuerte ({strong} bits).",
        "en": "the information threshold ({info} bits) cannot exceed the "
        "strong warning one ({strong} bits).",
    },
    "set_err_range": {
        "es": "{field} tiene que estar entre {low} y {high}.",
        "en": "{field} must be between {low} and {high}.",
    },
    "set_advanced": {"es": "Avanzado", "en": "Advanced"},
    "set_reset": {"es": "Volver al perfil", "en": "Back to the profile"},
    "set_reset_tip": {
        "es": "Deshace todos los cambios de las pestañas Perfil, Mezclas y R1.",
        "en": "Undoes every change in the Profile, Mixing and R1 tabs.",
    },
    "set_builtin_value": {
        "es": "Cambiado. En el perfil: {value}.",
        "en": "Changed. In the profile: {value}.",
    },
    "set_rejected": {
        "es": "No se acepta: {error}",
        "en": "Not accepted: {error}",
    },
    "pref_a_min": {
        "es": "Anonset mínimo para gastar",
        "en": "Minimum anonset to spend",
    },
    "pref_p_bit": {
        "es": "Precio del bit (sats)",
        "en": "Price of a bit (sats)",
    },
    "pref_max_inputs": {
        "es": "Máximo de entradas por pago",
        "en": "Maximum inputs per payment",
    },
    "pref_sybil_discount": {"es": "Descuento por sybils", "en": "Sybil discount"},
    "pref_min_blind_hops": {
        "es": "Saltos ciegos mínimos",
        "en": "Minimum blind hops",
    },
    "pref_cooldown_blocks": {
        "es": "Enfriamiento (bloques)",
        "en": "Cooldown (blocks)",
    },
    "pref_cooldown_severity": {
        "es": "Gasto antes del enfriamiento",
        "en": "Spend before the cooldown",
    },
    "pref_cooldown_bits": {
        "es": "Coste del gasto antes del enfriamiento (bits)",
        "en": "Cost of a spend before the cooldown (bits)",
    },
    "pref_r3_enabled": {
        "es": "Exigir madurez (R3)",
        "en": "Require maturity (R3)",
    },
    "pref_remix_mature": {
        "es": "Rellenar rondas con monedas ya maduras",
        "en": "Fill rounds with coins already mature",
    },
    "pref_solo_wait_blocks": {
        "es": "Espera de una moneda sola (bloques)",
        "en": "Wait of a lone coin (blocks)",
    },
    "pref_remix_cost_warning_pct": {
        "es": "Aviso si remezclar cuesta más del (%)",
        "en": "Warn if remixing costs more than (%)",
    },
    "pref_info_below_bits": {
        "es": "Solo información por debajo de (bits)",
        "en": "Only information below (bits)",
    },
    "pref_strong_from_bits": {
        "es": "Aviso fuerte desde (bits)",
        "en": "Strong warning from (bits)",
    },
    "pref_r1_permissive": {
        "es": "Modo permisivo de R1",
        "en": "Permissive R1",
    },
    "pref_r1_max_p": {
        "es": "Umbral de dilución (1/N)",
        "en": "Dilution threshold (1/N)",
    },
    "severity_info": {"es": "información", "en": "information"},
    "severity_warning": {"es": "aviso", "en": "warning"},
    "yes": {"es": "sí", "en": "yes"},
    "no": {"es": "no", "en": "no"},
    "set_r1_about": {
        "es": "R1 no deja gastar juntas monedas de grupos distintos. Ningún "
        "perfil lo relaja para el grupo identificado (la pareja de rastro "
        "financiero y sin rastro se decide en la pestaña Mezclas). En modo "
        "permisivo, un gasto así se permite con aviso fuerte si cada fundador "
        "del otro grupo queda diluido hasta 1/N o menos.",
        "en": "R1 does not let coins of different groups be spent together. No "
        "profile relaxes it for the identified group (financial trail with "
        "untraced is set in the Mixing tab). In permissive mode such a spend "
        "is allowed with a strong warning if every founder of the other group "
        "ends diluted to 1/N or less.",
    },
    "set_r1_warning": {
        "es": "Cuidado: el origen KYC no se borra nunca. Juntar una moneda "
        "identificada con otra sin rastro enlaza las dos para siempre, aunque el "
        "rastro esté diluido.",
        "en": "Careful: a KYC origin is never erased. Joining an identified coin "
        "with an untraced one links both forever, even if the trail is diluted.",
    },
    "set_groups_about": {
        "es": "A qué grupo de trazabilidad va cada clase de origen. Cambiarlo "
        "cambia qué se puede gastar junto.",
        "en": "Which traceability group each origin class goes to. Changing it "
        "changes what can be spent together.",
    },
    "set_long_term_feerate": {
        "es": "Comisión a largo plazo (sat/vB)",
        "en": "Long-term fee rate (sat/vB)",
    },
    "set_remix_fee": {
        "es": "Comisión de remezcla por ronda (sats)",
        "en": "Remix fee per round (sats)",
    },
    "set_default_value": {"es": "de serie ({value})", "en": "built-in ({value})"},
    "set_not_given": {"es": "sin indicar", "en": "not given"},
    "set_wait_forever": {
        "es": "hasta que llegue otra",
        "en": "until another one comes",
    },
    "set_stop_gap_none": {
        "es": "Solo en un directorio de datos.",
        "en": "Only in a data directory.",
    },
    "set_wasabi_port": {
        "es": "Puerto JSON-RPC de Wasabi",
        "en": "Wasabi JSON-RPC port",
    },
    "set_coordinator": {
        "es": "Coordinador habitual",
        "en": "Usual coordinator",
    },
    "set_coordinator_hint": {
        "es": "vacío: el de la mayoría de rondas confirmadas",
        "en": "empty: the one of most confirmed rounds",
    },
    "set_model_about": {
        "es": "Esto es el modelo, no una preferencia: se ve pero no se cambia. "
        'Lo explica el documento de diseño, en "Función de coste".',
        "en": "This is the model, not a preference: it is shown but not "
        'changed. The design document explains it, in "Función de coste".',
    },
    "set_model_col_item": {"es": "Concepto", "en": "Item"},
    "set_model_col_value": {"es": "Valor", "en": "Value"},
    "model_sens": {
        "es": "Sensibilidad de {cls}",
        "en": "Sensitivity of {cls}",
    },
    "model_pair_same_provider": {
        "es": "Pareja: dos depósitos del mismo proveedor",
        "en": "Pair: two deposits of the same provider",
    },
    "model_pair_kyc_id": {
        "es": "Pareja: otras de KYC o ID",
        "en": "Pair: other KYC or ID pairs",
    },
    "model_pair_same_class": {
        "es": "Pareja: con UNK o de la misma clase",
        "en": "Pair: with UNK or of the same class",
    },
    "model_pair_same_group": {
        "es": "Pareja: clases distintas del mismo grupo",
        "en": "Pair: different classes of the same group",
    },
    "model_pair_cross_group": {
        "es": "Pareja: grupos distintos (solo con R1 permisivo)",
        "en": "Pair: different groups (only with permissive R1)",
    },
    "model_link_bits": {
        "es": "Coste de un enlace completo, E (bits)",
        "en": "Cost of a full link, E (bits)",
    },
    "model_penalty_levels": {
        "es": "Niveles de sanción de remezcla",
        "en": "Remix penalty levels",
    },
    "confirm_settings": {
        "es": "¿Guardar estos ajustes?\n\n{changes}",
        "en": "Save these settings?\n\n{changes}",
    },
    "set_change_line": {
        "es": "{name}: antes {old}, ahora {new}",
        "en": "{name}: was {old}, now {new}",
    },
    "set_base": {"es": "Perfil de partida", "en": "Base profile"},
    "settings_saved": {"es": "Ajustes guardados.", "en": "Settings saved."},
    "settings_applied": {
        "es": "Ajustes aplicados a la cartera en memoria. Se guardan al exportar.",
        "en": "Settings applied to the wallet in memory. They are saved on export.",
    },
    "settings_unchanged": {
        "es": "Los ajustes no han cambiado.",
        "en": "The settings did not change.",
    },
    "pockets_short": {
        "es": "Grupos de monedas que se pueden gastar juntas sin bloqueo. Pulsa uno "
        "para seleccionar sus monedas.",
        "en": "Groups of coins that can be spent together without a block. Click one "
        "to select its coins.",
    },
    "cuts_short": {
        "es": "Sacar monedas por un servicio que rompe el rastro y traerlas de "
        "vuelta, cuando un pago no sale sin juntar grupos.",
        "en": "Sending coins through a service that breaks the trail and back, when a"
        " payment cannot go out without merging groups.",
    },
    "excl_short": {
        "es": "Excluye estas monedas en Wasabi antes de la próxima ronda. Rojo: "
        "obligatorias; amarillo: recomendadas.",
        "en": "Exclude these coins in Wasabi before the next round. Red: required; "
        "yellow: advised.",
    },
    "set_mix_short": {
        "es": "Qué orígenes se pueden gastar juntos: libre, con coste o bloqueo.",
        "en": "Which origins can be spent together: free, at a cost or blocked.",
    },
    "set_sisters_short": {
        "es": "Hermanas: monedas que salieron de la misma ronda o de la misma moneda.",
        "en": "Sisters: coins that came out of the same round or of the same coin.",
    },
    "set_r1_short": {
        "es": "R1: no gastar juntas monedas de grupos distintos.",
        "en": "R1: coins of different groups are not spent together.",
    },
    "reveal_short": {
        "es": "Marca lo que otros saben que es tuyo: una dirección, txid:vout o txid "
        "por línea, o un CSV.",
        "en": "Mark what others know is yours: one address, txid:vout or txid per "
        "line, or a CSV.",
    },
    "init_short": {
        "es": "Descriptores públicos de dos caminos (.../<0;1>/*), uno por línea.",
        "en": "Public two-path descriptors (.../<0;1>/*), one per line.",
    },
    "keys_short": {
        "es": "Deja vacío el xpub de una cuenta que no tengas.",
        "en": "Leave empty the xpub of an account you do not have.",
    },
    "proxy_short": {
        "es": "auto: Tor si responde; none: sin proxy; IP:PUERTO: ese proxy.",
        "en": "auto: Tor if it answers; none: no proxy; IP:PORT: that proxy.",
    },
    "source_cbf_short": {
        "es": "Nadie ve tus direcciones. Lo que no se ha confirmado todavía no se ve.",
        "en": "Nobody sees your addresses. What is not confirmed yet is not seen.",
    },
    "legend_deposit": {
        "es": "Depósito",
        "en": "Deposit",
    },
    "legend_mixed": {
        "es": "Mezclada",
        "en": "Mixed",
    },
    "legend_toxic": {
        "es": "Cambio tóxico",
        "en": "Toxic change",
    },
    "legend_other": {
        "es": "Otra",
        "en": "Other",
    },
    "legend_shared": {
        "es": "Compartido (\u00d7N)",
        "en": "Shared (\u00d7N)",
    },
    "legend_blind": {
        "es": "Discontinua: ronda",
        "en": "Dashed: round",
    },
}


def tr(key: str, lang: str) -> str:
    return STRINGS[key][lang]
