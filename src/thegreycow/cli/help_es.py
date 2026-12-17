"""Spanish help of ``tgc``: the help texts of the commands and options, and
the texts argparse itself writes (headings, usage, errors).

The parser is written in English; ``translate`` swaps each help text for its
Spanish one, and ``argparse_texts`` makes argparse write its own in Spanish
while ``main`` runs. A help text without a translation stays in English: a
test checks that none is missing. Metavariables (``KIND``, ``CLASS``) stay
as the usage line shows them.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager

__all__ = ["ARGPARSE_ES", "HELP_ES", "argparse_texts", "help_texts", "translate"]

HELP_ES: dict[str, str] = {
    "TheGreyCow: UTXO lineage engine": "TheGreyCow: motor de linaje de UTXOs",
    "show this help message and exit": "muestra esta ayuda y sale",
    "show program's version number and exit": "muestra la versión y sale",
    "language of the output": "idioma de la salida",
    "create a data directory": "crea un directorio de datos",
    "show or change how the chain is reached": (
        "muestra o cambia cómo se llega a la cadena"
    ),
    "read the chain": "lee la cadena",
    "label a deposit's origin": "etiqueta el origen de un depósito",
    "change the password": "cambia la contraseña",
    "encrypt a data directory of v0.2 to v0.6": (
        "cifra un directorio de datos de la v0.2 a la v0.6"
    ),
    "desktop demo simulator (needs Qt)": "simulador de escritorio (necesita Qt)",
    "desktop app on a data directory (needs Qt)": (
        "app de escritorio sobre un directorio de datos (necesita Qt)"
    ),
    "coinjoin candidates": "candidatos a coinjoin",
    "choose coins, write a PSBT": "elige monedas y escribe una PSBT",
    "most that can be sent in one transaction": (
        "lo máximo que se puede enviar en una transacción"
    ),
    "coins that can be spent together": "monedas que se pueden gastar juntas",
    "coins to exclude from the next coinjoin round": (
        "monedas que excluir de la siguiente ronda de coinjoin"
    ),
    "evaluate spending coins": "evalúa gastar unas monedas",
    "show a coin's genome": "muestra el genoma de una moneda",
    "show or change the active profile": "muestra o cambia el perfil activo",
    "roundtrips through a service that breaks the trail: when and which coins": (
        "roundtrips por un servicio que rompe el rastro: cuándo y qué monedas"
    ),
    "BIP-329 labels": "etiquetas BIP-329",
    "mark coins or addresses others know are yours": (
        "marca monedas o direcciones que otros saben que son tuyas"
    ),
    "machine-readable output": "salida para programas (JSON)",
    "read the data directory's password from standard input": (
        "lee la contraseña del directorio de datos de la entrada estándar"
    ),
    "public two-path descriptor (repeat for each account); - reads it from "
    "the standard input, out of the shell history": (
        "descriptor público de dos caminos (repetir para cada cuenta); - lo "
        "lee de la entrada estándar, fuera del historial de la terminal"
    ),
    "master fingerprint, with --xpub instead of descriptors": (
        "huella maestra, con --xpub en vez de descriptores"
    ),
    "account xpub, KIND segwit or taproot (repeat for each account); KIND:- "
    "reads it from the standard input, out of the shell history": (
        "xpub de la cuenta, KIND segwit o taproot (repetir para cada cuenta); "
        "KIND:- la lee de la entrada estándar, fuera del historial de la "
        "terminal"
    ),
    "preset for the key origin path of each --xpub": (
        "camino de origen de la clave de cada --xpub, ya preparado"
    ),
    "key origin path of an --xpub instead of the preset, like 84h/0h/0h": (
        "camino de origen de la clave de una --xpub en vez del preparado, "
        "como 84h/0h/0h"
    ),
    "read the chain from this Electrum server, like tcp://127.0.0.1:50001 "
    "(default: compact block filters from Bitcoin nodes)": (
        "lee la cadena de este servidor Electrum, como tcp://127.0.0.1:50001 "
        "(por defecto: filtros compactos de bloques de nodos de Bitcoin)"
    ),
    "a node that serves compact block filters (IP addresses only; default: "
    "the nodes the DNS seeds give)": (
        "un nodo que sirve filtros compactos de bloques (solo direcciones IP; "
        "por defecto: los nodos que den las semillas DNS)"
    ),
    "mainnet: no transaction before this block (the first sync is shorter)": (
        "mainnet: ninguna transacción antes de este bloque (la primera "
        "sincronización es más corta)"
    ),
    "SOCKS5 proxy (default auto: Tor on 127.0.0.1:9050 or 9150 when it answers)": (
        "proxy SOCKS5 (por defecto auto: Tor en 127.0.0.1:9050 o 9150 si responde)"
    ),
    "a remote Electrum server may be used without Tor (it sees your IP)": (
        "se puede usar un servidor Electrum remoto sin Tor (ve tu IP)"
    ),
    "compact filters: replace the nodes (repeat for several)": (
        "filtros compactos: sustituye los nodos (repetir para varios)"
    ),
    "compact filters: the DNS seeds": "filtros compactos: las semillas DNS",
    "txid (every own output) or txid:vout": (
        "txid (todas las salidas propias) o txid:vout"
    ),
    "CLASS or CLASS:provider, e.g. KYC:Kraken; without it, the suggestions "
    "are listed": (
        "CLASS o CLASS:proveedor, por ejemplo KYC:Kraken; sin ella, se "
        "listan las sugerencias"
    ),
    "label with suggestion N (default 1)": (
        "etiqueta con la sugerencia N (por defecto la 1)"
    ),
    "delete the plain files without asking": (
        "borra los archivos sin cifrar sin preguntar"
    ),
    "wallet or scenario file, or a directory of them (default: examples)": (
        "archivo de cartera o de escenario, o un directorio de ellos (por "
        "defecto: los ejemplos)"
    ),
    "data directory (asked for if new)": (
        "directorio de datos (se pregunta si es nuevo)"
    ),
    "sats": "sats",
    "send the most possible without a serious warning (no change)": (
        "envía lo máximo posible sin un aviso serio (sin cambio)"
    ),
    "sat/vB": "sat/vB",
    "a built-in or named profile (default: the wallet's active one)": (
        "un perfil de serie o con nombre (por defecto: el activo de la cartera)"
    ),
    "which option (1-3)": "qué opción (1-3)",
    "do not use this coin (repeatable)": "no usar esta moneda (repetible)",
    "write the PSBT here (base64)": "escribe la PSBT aquí (base64)",
    "write a binary PSBT": "escribe una PSBT binaria",
    "overwrite the PSBT file": "sobrescribe el archivo de la PSBT",
    "data directory or wallet file": "directorio de datos o archivo de cartera",
    "destination address": "dirección de destino",
    "current height (enables R9)": "altura actual (activa R9)",
    "sat/vB, for each pocket's max": "sat/vB, para el máximo de cada bolsillo",
    "give the round to this group instead of the most sensitive one": (
        "da la ronda a este grupo en vez de al más sensible"
    ),
    "also print Wasabi's RPC calls": "muestra también las llamadas RPC a Wasabi",
    "Wasabi wallet name for the RPC calls": (
        "nombre de la cartera de Wasabi para las llamadas RPC"
    ),
    "Wasabi JSON-RPC port (default: the wallet's, else 37128)": (
        "puerto JSON-RPC de Wasabi (por defecto: el de la cartera, o 37128)"
    ),
    "comma-separated coin ids": "ids de monedas separados por comas",
    "current height (enables R9); default: the synced tip, if any": (
        "altura actual (activa R9); por defecto: la punta sincronizada, si la hay"
    ),
    "evaluate registering the coins in the same round instead": (
        "evalúa en cambio registrar las monedas en la misma ronda"
    ),
    "start from this profile": "parte de este perfil",
    "drop the changes over the base": "quita los cambios sobre la base",
    "change one setting (repeat for more), e.g. a_min=10 or r1_max_p=1/1000": (
        "cambia un ajuste (repetir para más), por ejemplo a_min=10 o r1_max_p=1/1000"
    ),
    "create a roundtrip": "crea un roundtrip",
    "which coins to send on a roundtrip": "qué monedas enviar a un roundtrip",
    "send one coin on a roundtrip": "envía una moneda a un roundtrip",
    "mark a return": "marca una vuelta",
    "the roundtrips and their state": "los roundtrips y su estado",
    "forget an unsent roundtrip": "olvida un roundtrip que no ha enviado nada",
    "roundtrip settings": "ajustes de los roundtrips",
    "short id: lowercase, digits, dashes": ("id corto: minúsculas, cifras y guiones"),
    "a new address of your wallet for the return": (
        "una dirección nueva de tu cartera para la vuelta"
    ),
    "sats to pay": "sats que pagar",
    "repeatable": "repetible",
    "txid:vout": "txid:vout",
    "txid:vout of the deposit that came back": ("txid:vout del depósito que volvió"),
    "blocks, or 'default'": "bloques, o 'default'",
    "percent, or 'default'": "porcentaje, o 'default'",
    "sats, or 'default'": "sats, o 'default'",
    "sats of a large payment, or 'none'": "sats de un pago grande, o 'none'",
    "e.g. monero=2.5 or fedimint=0.3+500, or KIND=default": (
        "por ejemplo monero=2.5 o fedimint=0.3+500, o KIND=default"
    ),
    "check what a label file assigns": ("comprueba qué asigna un archivo de etiquetas"),
    "write labels": "escribe las etiquetas",
    "add the genome summary to each label (it reveals the genome to anyone "
    "who sees the file)": (
        "añade el resumen del genoma a cada etiqueta (revela el genoma a "
        "quien vea el archivo)"
    ),
    "overwrite the output": "sobrescribe la salida",
    "Without NAME, list the revelations. With NAME, put the given references "
    "(addresses, txid:vout or txid) in that revelation; those that are not "
    "of the wallet are counted and not kept.": (
        "Sin NAME, lista las revelaciones. Con NAME, mete en esa revelación "
        "las referencias dadas (direcciones, txid:vout o txid); las que no "
        "son de la cartera se cuentan y no se guardan."
    ),
    "e.g. leak-2025: lowercase, digits, dashes": (
        "por ejemplo leak-2025: minúsculas, cifras y guiones"
    ),
    "address, txid:vout or txid": "dirección, txid:vout o txid",
    "text (one per line) or CSV (first reference of each row); '-' reads "
    "standard input, after the password line with --password-stdin": (
        "texto (una por línea) o CSV (primera referencia de cada fila); '-' "
        "lee la entrada estándar, tras la línea de la contraseña con "
        "--password-stdin"
    ),
    "undo revelation NAME": "deshace la revelación NAME",
}
"""English help text to Spanish."""

ARGPARSE_ES: dict[str, str] = {
    "usage: ": "uso: ",
    "positional arguments": "argumentos posicionales",
    "options": "opciones",
    "%(heading)s:": "%(heading)s:",
    " (default: %(default)s)": " (por defecto: %(default)s)",
    "show this help message and exit": HELP_ES["show this help message and exit"],
    "show program's version number and exit": HELP_ES[
        "show program's version number and exit"
    ],
    "%(prog)s: error: %(message)s\n": "%(prog)s: error: %(message)s\n",
    "argument %(argument_name)s: %(message)s": (
        "argumento %(argument_name)s: %(message)s"
    ),
    "unrecognized arguments: %s": "argumentos no reconocidos: %s",
    "not allowed with argument %s": "no se admite junto con el argumento %s",
    "ignored explicit argument %r": "argumento explícito %r ignorado",
    "the following arguments are required: %s": (
        "faltan estos argumentos obligatorios: %s"
    ),
    "one of the arguments %s is required": "falta uno de los argumentos %s",
    "expected one argument": "se esperaba un argumento",
    "expected at most one argument": "se esperaba como mucho un argumento",
    "expected at least one argument": "se esperaba al menos un argumento",
    "expected %s argument": "se esperaba %s argumento",
    "expected %s arguments": "se esperaban %s argumentos",
    "ambiguous option: %(option)s could match %(matches)s": (
        "opción ambigua: %(option)s puede ser %(matches)s"
    ),
    "unexpected option string: %s": "opción inesperada: %s",
    "invalid %(type)s value: %(value)r": "valor %(type)s no válido: %(value)r",
    "invalid choice: %(value)r (choose from %(choices)s)": (
        "opción no válida: %(value)r (elige entre %(choices)s)"
    ),
    "can't open '%(filename)s': %(error)s": (
        "no se puede abrir '%(filename)s': %(error)s"
    ),
}
"""The texts argparse writes itself (Python 3.12), to Spanish."""


def translate(parser: argparse.ArgumentParser, lang: str) -> None:
    """Swap every help text of ``parser`` and its subcommands for the one in
    ``lang``. English is the language they are written in."""
    if lang == "en":
        return
    for p in _parsers(parser):
        if p.description:
            p.description = HELP_ES.get(p.description, p.description)
        for action in p._actions:
            if action.help and action.help is not argparse.SUPPRESS:
                action.help = HELP_ES.get(action.help, action.help)
            if isinstance(action, argparse._SubParsersAction):
                for choice in action._choices_actions:
                    if choice.help:
                        choice.help = HELP_ES.get(choice.help, choice.help)


def help_texts(parser: argparse.ArgumentParser) -> list[str]:
    """Every help text of ``parser`` and its subcommands, each once."""
    found: list[str] = []
    for p in _parsers(parser):
        texts = [p.description] + [
            a.help for a in p._actions if a.help is not argparse.SUPPRESS
        ]
        for action in p._actions:
            if isinstance(action, argparse._SubParsersAction):
                texts += [c.help for c in action._choices_actions]
        found += [t for t in texts if t and t not in found]
    return found


def _parsers(parser: argparse.ArgumentParser) -> Iterator[argparse.ArgumentParser]:
    yield parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub in dict.fromkeys(action.choices.values()):
                yield from _parsers(sub)


@contextmanager
def argparse_texts(lang: str) -> Iterator[None]:
    """argparse writes its own texts in ``lang`` inside the block. It reads
    them through its module's ``_`` and ``ngettext``; both are put back."""
    if lang == "en":
        yield
        return
    # getattr and setattr: the typeshed stubs of argparse do not list them.
    plain: Callable[[str], str] = getattr(argparse, "_")  # noqa: B009
    plural: Callable[[str, str, int], str] = getattr(argparse, "ngettext")  # noqa: B009

    def one(text: str) -> str:
        return ARGPARSE_ES.get(text, plain(text))

    def many(singular: str, plural_text: str, n: int) -> str:
        text = singular if n == 1 else plural_text
        return ARGPARSE_ES.get(text, plural(singular, plural_text, n))

    setattr(argparse, "_", one)  # noqa: B010
    setattr(argparse, "ngettext", many)  # noqa: B010
    try:
        yield
    finally:
        setattr(argparse, "_", plain)  # noqa: B010
        setattr(argparse, "ngettext", plural)  # noqa: B010
