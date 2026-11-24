"""Who may send a CAS, and what kind of CAS it is (#359).

A Consolidated Account Statement is believed only when Gmail's own
``Authentication-Results`` says a domain on :data:`CAS_DKIM_DOMAINS` signed it
(``dkim_domain`` on the evidence, #353) — the same rule as the bank allowlist in
``trust.py``, kept here as its own constant so the holdings import never widens
who may move money. A domain matches itself or any subdomain, never a look-alike.

The CAS kind says who issued the statement. Depositories (NSDL, CDSL) issue one
consolidated statement per PAN covering demat accounts at *both* depositories
plus mutual-fund folios; the registrars (CAMS, KFintech, and MF Central which
both run) issue a consolidated mutual-fund statement. So a statement replaces
the previous one of the same **scope** — ``depository`` for NSDL/CDSL, ``rta``
for CAMS/KFintech — and a newer CDSL statement supersedes an older NSDL one.
"""

from __future__ import annotations

import re

# (DKIM domain, CAS kind). One constant: a review sees every CAS sender here.
CAS_DKIM_DOMAINS: dict[str, str] = {
    "nsdl.co.in": "nsdl",
    "nsdl.com": "nsdl",
    "cdslstatement.com": "cdsl",
    "cdslindia.com": "cdsl",
    "camsonline.com": "cams",
    "kfintech.com": "kfintech",
    # MF Central is run jointly by CAMS and KFintech; its CAS is the same
    # consolidated mutual-fund statement, so it shares their scope.
    "mfcentral.com": "cams",
}

CAS_KINDS = ("nsdl", "cdsl", "cams", "kfintech")
CAS_SCOPES = {"nsdl": "depository", "cdsl": "depository", "cams": "rta", "kfintech": "rta"}

# A subject that names a CAS even when the model read the email as something else.
_CAS_SUBJECT_RE = re.compile(r"consolidated\s+account\s+statement|\be-?cas\b", re.IGNORECASE)
_CAS_FILENAME_RE = re.compile(r"(?<![a-z])e?cas(?![a-z])|consolidated", re.IGNORECASE)
# NSDL's NPS CRA shares the nsdl.co.in parent but never sends a holdings CAS.
_EXCLUDED_SUBDOMAINS = ("npscra.nsdl.co.in",)


def cas_kind_for_domain(dkim_domain: str | None) -> str | None:
    """``nsdl`` | ``cdsl`` | ``cams`` | ``kfintech`` for a trusted CAS signer, else ``None``."""
    if not dkim_domain:
        return None
    domain = dkim_domain.lower().strip(".")
    for excluded in _EXCLUDED_SUBDOMAINS:
        if domain == excluded or domain.endswith("." + excluded):
            return None
    for candidate in sorted(CAS_DKIM_DOMAINS, key=len, reverse=True):
        if domain == candidate or domain.endswith("." + candidate):
            return CAS_DKIM_DOMAINS[candidate]
    return None


def scope_of(cas_kind: str) -> str:
    return CAS_SCOPES.get(cas_kind, cas_kind)


def looks_like_cas(subject: str | None, filenames: tuple[str, ...] = ()) -> bool:
    """The subject or an attachment name says CAS.

    The model reading the email as a ``statement`` is not enough: the same signers
    send AGM and e-voting notices, NPS statements and fund notices with a PDF, and
    none of them is a CAS. Every real NSDL, CDSL, CAMS and KFintech CAS names itself
    in its subject or file name. Independent of whether the extraction pass has
    read the email yet.
    """
    if _CAS_SUBJECT_RE.search(subject or ""):
        return True
    return any(_CAS_FILENAME_RE.search(name or "") for name in filenames)
