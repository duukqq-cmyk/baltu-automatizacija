"""Lietotāju pieteikšanās (Streamlit st.login, OpenID Connect — Google vai Microsoft Entra ID).

Ieslēdzas, kad secrets ir sadaļa [auth]. Kas drīkst ienākt — sadaļā [piekluve]:

    [auth]
    redirect_uri = "https://<app>.streamlit.app/oauth2callback"
    cookie_secret = "<gara nejauša virkne>"
    client_id = "..."
    client_secret = "..."
    server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

    [piekluve]
    domeni = ["uznemums.lv"]             # visi ar e-pastu šajā domēnā
    epasti = ["kads.cits@gmail.com"]     # papildus atsevišķi e-pasti

Pāreja uz Microsoft 365: server_metadata_url =
"https://login.microsoftonline.com/<tenant-id>/v2.0/.well-known/openid-configuration"
un Entra ID app reģistrācijas client_id / client_secret.
"""
from __future__ import annotations

import hashlib
import hmac
import time
from typing import Iterable

import streamlit as st


def atlauts(epasts: str | None, domeni: Iterable[str] = (), epasti: Iterable[str] = ()) -> bool:
    """Vai e-pasts ir atļauto sarakstā (pēc precīza e-pasta vai domēna)."""
    e = (epasts or "").strip().lower()
    if "@" not in e:
        return False
    if e in {x.strip().lower() for x in epasti}:
        return True
    domens = e.rsplit("@", 1)[1]
    return domens in {d.strip().lower().lstrip("@") for d in domeni}


def _secrets_sadala(nos: str) -> dict:
    try:
        return dict(st.secrets.get(nos, {}) or {})
    except Exception:  # noqa: BLE001 — nav secrets.toml
        return {}


def pieteiksanas_ieslegta() -> bool:
    return bool(_secrets_sadala("auth"))


def _app_parole() -> str:
    try:
        return str(st.secrets.get("APP_PAROLE", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def parole_ieslegta() -> bool:
    """Pagaidu aizsardzība: viena kopīga parole (secrets APP_PAROLE), kamēr nav [auth]."""
    return bool(_app_parole())


PAROLES_SESIJA_SEK = 3600          # pēc paroles ievades pieteikšanās derīga 1 stundu
_SIKFAILS = "baltu_parole"


def paroles_zetons(parole: str, deriga_lidz: int) -> str:
    """Parakstīts zetons "<derīgs līdz>.<hmac>" — sīkdatnei; paroles maiņa visus zetonus anulē."""
    paraksts = hmac.new(parole.encode(), f"baltu:{deriga_lidz}".encode(), hashlib.sha256).hexdigest()
    return f"{deriga_lidz}.{paraksts}"


def zetons_derigs(zetons: str | None, parole: str, tagad: float | None = None) -> int | None:
    """Atgriež derīguma beigu laiku (unix sek.), ja zetons ir īsts un nav beidzies; citādi None."""
    try:
        lidz_s, _ = (zetons or "").split(".", 1)
        lidz = int(lidz_s)
    except ValueError:
        return None
    if not parole or lidz <= (tagad if tagad is not None else time.time()):
        return None
    return lidz if hmac.compare_digest(zetons, paroles_zetons(parole, lidz)) else None


def _sikfaila_zetons() -> str | None:
    try:
        return st.context.cookies.get(_SIKFAILS)
    except Exception:  # noqa: BLE001 — vecāka Streamlit versija vai nav konteksta
        return None


def _ierakstit_sikfailu(zetons: str, max_age: int) -> None:
    """Saglabā zetonu pārlūka sīkdatnē, lai pieteikšanās izdzīvo savienojuma pārrāvumu / lapas pārlādi."""
    js = (f"<script>document.cookie = '{_SIKFAILS}={zetons}; Max-Age={max_age}; Path=/; SameSite=Lax'"
          f" + (location.protocol === 'https:' ? '; Secure' : '');</script>")
    try:
        st.html(js, unsafe_allow_javascript=True)
    except TypeError:  # Streamlit < 1.50
        import streamlit.components.v1 as components
        components.html(js.replace("document.cookie", "window.parent.document.cookie"), height=0)


def prasit_paroli() -> None:
    """Kopīgā parole; pēc ievades derīga PAROLES_SESIJA_SEK (arī pēc lapas pārlādes / savienojuma pārrāvuma)."""
    ss = st.session_state
    parole = _app_parole()
    tagad = time.time()
    lidz = ss.get("_parole_lidz")
    if not lidz or lidz <= tagad:
        lidz = zetons_derigs(_sikfaila_zetons(), parole, tagad)
        if lidz:
            ss["_parole_lidz"] = lidz
    if lidz and lidz > tagad:
        if ss.pop("_parole_jauns_zetons", None):
            _ierakstit_sikfailu(paroles_zetons(parole, int(lidz)), int(lidz - tagad))
        return
    ss.pop("_parole_lidz", None)
    st.title(":material/lock: Automatizācijas platforma")
    with st.form("parole"):
        ievade = st.text_input("Parole", type="password")
        if st.form_submit_button("Ieiet", type="primary"):
            if hmac.compare_digest(ievade.encode(), parole.encode()):
                ss["_parole_lidz"] = int(tagad) + PAROLES_SESIJA_SEK
                ss["_parole_jauns_zetons"] = True
                st.rerun()
            st.error("Nepareiza parole.")
    st.stop()


def prasit_pieteiksanos() -> None:
    """Aptur lapu, ja lietotājs nav pieteicies vai nav atļauto sarakstā."""
    if not st.user.get("is_logged_in", False):
        st.title(":material/forest: Automatizācijas platforma")
        st.write("Lai turpinātu, piesakies ar sava uzņēmuma kontu.")
        if st.button(":material/login: Pieteikties", type="primary"):
            st.login()
        st.stop()

    piekluve = _secrets_sadala("piekluve")
    epasts = st.user.get("email")
    verificets = st.user.get("email_verified", True) not in (False, "false")
    if not (verificets and atlauts(epasts, piekluve.get("domeni", []), piekluve.get("epasti", []))):
        st.error(f"Kontam **{epasts or '?'}** nav piekļuves šai platformai. "
                 "Lūdz administratoru tevi pievienot vai piesakies ar citu kontu.")
        if st.button(":material/logout: Iziet"):
            st.logout()
        st.stop()

    # Vārds izmaiņu vēsturei un saglabātajiem priekšvērtējumiem
    st.session_state["lietotaja_vards"] = st.user.get("name") or epasts


def lietotaja_josla() -> None:
    """Sānjoslā: kas pieteicies + izrakstīšanās."""
    st.sidebar.caption(f":material/person: {st.user.get('name') or ''}  \n{st.user.get('email') or ''}")
    if st.sidebar.button(":material/logout: Iziet", use_container_width=True):
        st.logout()
