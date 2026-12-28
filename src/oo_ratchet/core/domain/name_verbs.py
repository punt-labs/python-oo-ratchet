"""Whether a function name says what the function does: does it hold a verb."""

from __future__ import annotations

_VERB_WORDS = """
    accept add adopt advise allow analyze answer append apply ask assert assign
    attach audit await begin bind bless block break build bump cache calculate
    call cancel capture cast cause change check choose claim classify clean clear
    climb close collect combine commit compare compile compose compute configure
    confirm connect consume contain convert copy count cover create cross cut
    decide declare decode deep define delete deliver deny derive describe detect
    diff disable discover dispatch display do drop dump emit enable encode end
    enforce ensure enter escape evaluate exclude execute exist exit expand expect
    explain export extend extract fail fetch fill filter find finish fit fix
    flag flatten flush fold follow forget format gather generate get give go
    group grow guard handle hash have hide hold ignore imply import include
    index infer init inspect install invoke is iterate join judge keep key know
    lack launch lay leave let lift limit link list listen load locate lock log
    look lower main make map mark match measure merge migrate mock move name
    need normalize note notify observe offer omit open order outline overlap
    override pack pair parse pass patch pick place plan poll pop post predict
    prepare present preview print probe process produce project prove prune
    publish pull push put query queue raise rank reach read rebuild receive
    record recover redact reduce refresh refuse register reject relax release
    reload remove rename render repair repeat replace reply report request
    require rescan reset resolve respond restore restrict resume retry return
    reuse reverse revert review rewrite run satisfy save say scan score search
    see select send serialize serve set settle setup shape share shift show
    shrink sign skip slice sort spawn spell split stage stand start state stop
    store strip submit suggest summarize support suppress swap sync take tally
    teardown tell test throw tighten tokenize touch trace track transform trim
    try turn type uninstall unlock unpack update upgrade use validate verify
    view visit wait walk warn watch widen wire within wrap write yield
"""
_LEADING_WORDS = "as at by can for from has is must needs of on should to was with"
_VERBS = frozenset(_VERB_WORDS.split())
_LEADING = frozenset(_LEADING_WORDS.split())


def has_verb(name: str) -> bool:
    """Return whether ``name`` reads as doing or asking something.

    A word of the name is a verb, with or without a third-person ``s``, or the
    name starts as a conversion or a question does (``from_``, ``is_``).
    """
    words = name.strip("_").lower().split("_")
    if words[0] in _LEADING:
        return True
    return any(w in _VERBS or w.removesuffix("s") in _VERBS for w in words)
