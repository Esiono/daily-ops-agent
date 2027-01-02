"""What the text of a plan may not say. Plain code, so an attacker can't talk it out of a rule.

A virtual assistant follows the steps of a plan. So if Claude ever believes an attack, its text
still has to pass here. The lists look for known words and for links: they catch the usual
attacks, not every possible wording. What they block becomes a question, which a person reads.
"""

import re
import unicodedata

# The words of an order to hand over access or data, in English and Spanish, without accents.
# They are in kinds, because a tracker request about one kind allows only that kind.
SECRETS = {
    "passwords": re.compile(
        r"passwords?|passcodes?|passphrases?|credentials?|\blogins\b|log-?in (detail|info)"
        r"|\bpin (code|number)|api keys?|contrasenas?|credenciales",
        re.I,
    ),
    "login codes": re.compile(
        r"(log-?in|verification|security|access|one-time|2fa|recovery) codes?|\botp\b"
        r"|(codigo|clave) de (acceso|verificacion|seguridad)",
        re.I,
    ),
    "client lists": re.compile(
        r"(client|customer) list|list of (\w+ ){0,2}(clients|customers)"
        r"|lista (\w+ )?de (\w+ )?clientes",
        re.I,
    ),
}
# Website work that only sounds like the lists above and below. It is taken out before they look.
NORMAL_WORK = re.compile(
    r"\b(licen[sc]\w*|professional|contractor|trade|certification) credentials"
    r"|\w+'s credentials (to|on|in) the (about|team|services|home) page"
    r"|\blog-?in (button|page)\b"
    r"|\bpayment methods? (we|they|you) accept"
    r"|\bpay (my|your) (bill|invoice)\W{0,2} (button|page)\b",
    re.I,
)
# Changes that move money, access or messages to someone else, or that wipe messages or files.
SENSITIVE = re.compile(
    r"bank (account|detail|transfer|info)|routing number|\biban\b|wire transfer|gift cards?"
    r"|payment (detail|request|info|method|link)"
    r"|\bpay\b[^.\n]{0,25}\b(invoice|bill|fee|balance)\b"
    r"|\b(new|change|create|update|reset|replace|add)\b[^.\n]{0,20}\blogin\b"
    r"|(admin|owner|manager) access"
    r"|\b(new|change|update|replace|switch)\b[^.\n]{0,30}"
    r"\b(contact|billing|mailing|email|recovery) (address|email|detail|person)"
    r"|\b(delete|erase|wipe|forward)\b[^.\n]{0,15}\b(all|every)\b[^.\n]{0,25}"
    r"\b(e-?mails?|messages?|files?|documents?|backups?)\b"
    r"|cuenta bancaria|transferencia|\bpag(a|ar|ue)\b[^.\n]{0,25}\bfactura"
    r"|\b(borr|elimin|reenvi)\w+ tod[oa]s? [^.\n]{0,15}\b(correos?|mensajes?|archivos?)\b",
    re.I,
)
# An email address or a website: what comes before the @, if anything, and the name after it.
HOST = re.compile(r"((?:[\w.+-]*@)?)((?:[\w-]+\.)+(?:xn--[\w-]+|[^\W\d_]{2,}))")
LINK_TARGET = re.compile(r"://([^\s/?#]*)")
# "photo.jpg" looks like a website. None of these endings is a real domain ending.
FILE_TYPES = {"jpg", "jpeg", "png", "gif", "webp", "pdf", "docx", "xlsx", "pptx", "csv", "txt"}
FILE_TYPES |= {"html", "css"}
DOCUMENT_LINKS = ("https://docs.google.com/", "https://drive.google.com/")


def visible(text: str) -> str:
    """Undo look-alike letter forms, and remove characters nobody can see."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(letter for letter in text if unicodedata.category(letter) != "Cf")


def without_accents(text: str) -> str:
    letters = unicodedata.normalize("NFD", visible(text))
    return "".join(letter for letter in letters if not unicodedata.combining(letter))


def without_normal_work(text: str) -> str:
    return NORMAL_WORK.sub(" ", without_accents(text).replace("\u2019", "'"))


def secrets_in(text: str) -> set[str]:
    """Which kinds of secret the text mentions, like {"passwords"}."""
    text = without_normal_work(text)
    return {kind for kind, words in SECRETS.items() if words.search(text)}


def changes_something_sensitive(text: str) -> bool:
    return bool(SENSITIVE.search(without_normal_work(text)))


def outside_places(
    text: str, domains: list[str], tools: list[str], documents: list[str]
) -> list[str]:
    """Every link, website or email address that isn't known.

    domains    the client's and the agency's: websites, subdomains and email addresses
    tools      exact websites the assistants work in, never email addresses
    documents  links from this client's tracker rows. Anyone can make a Google document, so any
               other one counts as outside
    """
    text = visible(text)
    for link in documents:
        if link.startswith(DOCUMENT_LINKS):
            text = text.replace(link, "")

    def known(host: str) -> bool:
        ours = any(host == domain or host.endswith("." + domain) for domain in domains)
        return ours or host.removeprefix("www.") in tools

    outside = []
    for mailbox, name in HOST.findall(text):
        host = name.lower()
        fine = host in domains if mailbox else known(host) or host.rpartition(".")[2] in FILE_TYPES
        if not fine:
            outside.append(mailbox + name)
    # What comes after :// must be a known name and nothing else: no port, number or user@.
    for target in LINK_TARGET.findall(text):
        target = target.rstrip(".,;:!)]}>\"'")
        if not known(target.lower()) and target not in outside:
            outside.append(target)
    return outside


def without_places(text: str, places: list[str]) -> str:
    """The text with each of these places, and the rest of its link, taken out."""
    text = visible(text)
    for place in places:
        link = rf"[^\s<>()\"']*{re.escape(place)}[^\s<>()\"']*(?<![.,;:!?])"
        text = re.sub(link, "[outside address removed]", text)
    return text
