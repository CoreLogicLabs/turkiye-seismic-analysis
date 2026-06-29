"""Fetch the Türkiye earthquake catalog from the USGS FDSN Event API.

Pulls events inside the Türkiye bounding box for the configured time window and
magnitude floor as CSV, then saves the raw response to ``data/raw/``.

Design notes:
  * TLS uses the operating-system trust store via ``truststore`` (matches prior
    projects). Certificate verification is NEVER disabled.
  * The response is decoded as UTF-8 explicitly so Turkish characters in the
    ``place`` field survive (e.g. "Göksun", not "G�ksun").
  * A single query suffices at M>=3 (~13k < the 20k server cap). Before
    fetching we ask the /count endpoint; if the true count exceeds the cap we
    warn that time-paging would be required (paging is intentionally NOT
    implemented at this scope).

Run from the project root:  ``python -m src.fetch``
"""

import logging
import sys

# Route TLS through the OS trust store (do NOT disable verification).
try:
    import truststore

    truststore.inject_into_ssl()
    _TRUSTSTORE = True
except Exception:  # pragma: no cover - truststore is best-effort
    _TRUSTSTORE = False

import requests

from . import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("fetch")


def _session() -> requests.Session:
    """A requests session with a polite, identifying User-Agent."""
    s = requests.Session()
    s.headers.update({"User-Agent": config.USER_AGENT})
    return s


def _base_params() -> dict:
    """Common FDSN query parameters from config (bbox + window + magnitude)."""
    params = dict(config.BBOX)
    params.update(
        starttime=config.START_DATE,
        endtime=config.END_DATE,
        minmagnitude=config.MIN_MAGNITUDE,
    )
    return params


def expected_count(session: requests.Session, timeout: int = 60) -> int:
    """Return the true number of matching events via the fast /count endpoint.

    This lets us detect (before downloading) whether the result would exceed the
    server-side 20k cap and silently truncate.
    """
    params = _base_params()
    params["format"] = "text"
    resp = session.get(config.USGS_COUNT_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    return int(resp.text.strip())


def fetch_csv(session: requests.Session, timeout: int = 120) -> str:
    """Fetch matching events as CSV text (decoded UTF-8)."""
    params = _base_params()
    params.update(format="csv", orderby="time")
    resp = session.get(config.USGS_QUERY_URL, params=params, timeout=timeout)
    resp.raise_for_status()
    # Decode explicitly as UTF-8 rather than trusting requests' charset guess.
    return resp.content.decode("utf-8")


def fetch(save: bool = True) -> str:
    """Fetch the Türkiye catalog and (optionally) save the raw CSV.

    Returns the raw CSV text. Logs the record count and warns if the configured
    scope would exceed the FDSN single-query cap.
    """
    logger.info(
        "TLS via OS trust store: %s", "truststore" if _TRUSTSTORE else "requests default"
    )
    session = _session()

    logger.info(
        "Query scope: bbox lat[%s, %s] lon[%s, %s], %s..%s, M>=%s",
        config.BBOX["minlatitude"],
        config.BBOX["maxlatitude"],
        config.BBOX["minlongitude"],
        config.BBOX["maxlongitude"],
        config.START_DATE,
        config.END_DATE,
        config.MIN_MAGNITUDE,
    )

    # Pre-flight count: detect truncation risk before downloading.
    try:
        n_expected = expected_count(session)
        logger.info("Expected matching events (/count): %d", n_expected)
        if n_expected > config.USGS_MAX_QUERY:
            logger.warning(
                "Expected count %d exceeds the FDSN single-query cap of %d. The "
                "CSV will be TRUNCATED. Implement time-paging (split the window) "
                "before relying on this result.",
                n_expected,
                config.USGS_MAX_QUERY,
            )
    except Exception as exc:  # count is advisory; don't abort the fetch
        logger.warning("Could not pre-fetch /count (%s); continuing.", exc)

    csv_text = fetch_csv(session)
    # Row count = non-empty lines minus the header.
    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    n_rows = max(len(lines) - 1, 0)
    logger.info("Fetched %d records.", n_rows)

    if n_rows >= config.USGS_MAX_QUERY:
        logger.warning(
            "Fetched rows (%d) reached the %d cap -> result is likely truncated; "
            "time-paging needed.",
            n_rows,
            config.USGS_MAX_QUERY,
        )

    if save:
        config.RAW_DIR.mkdir(parents=True, exist_ok=True)
        config.RAW_CSV.write_text(csv_text, encoding="utf-8")
        logger.info("Saved raw CSV -> %s", config.RAW_CSV.relative_to(config.PROJECT_ROOT))

    return csv_text


def main() -> None:
    # Make stdout UTF-8 safe on Windows consoles (place names, log text).
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    fetch(save=True)


if __name__ == "__main__":
    main()
