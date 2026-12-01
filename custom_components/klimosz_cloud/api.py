"""Client for the observed i-Klimosz web protocol. Never logs credentials."""
from __future__ import annotations

import json
import re
import ssl
import threading
import time
import urllib.request
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import certifi
import requests
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs7
from requests.adapters import HTTPAdapter

WEB = "https://www.i-klimosz.pl"
PANEL = "https://panel.i-klimosz.pl"
STATUS = "/radixMultiStatus?list=[16,40,15,0,0,15],"
HOSTS = {"www.i-klimosz.pl", "panel.i-klimosz.pl"}
PATHS = {"/sollogin", "/solmain", "/solserwisdata", "/solgopanel", "/login",
         "/gopanel", "/radixnologin", "/radixMultiStatus", "/radixInfoEnt", "/radixCmd"}
EXPIRED_PATHS = {"/radixexpired", "/radixnologin"}
GATEWAY_FAILED = re.compile(r'"reply"\s*:\s*"?(radix_is_busy|failed)"?\s*[,}]')
BURNER = {0: "starting", 1: "off", 2: "starting", 3: "stabilizing", 4: "work", 5: "support", 6: "stopping"}
MODES = {0: "summer", 1: "autumn", 2: "winter", 3: "winter_dhw", 4: "winter_dhw_schedule", 5: "auto"}
MODE_VALUES = {name: value for value, name in MODES.items()}
# Parameters whose radixCmd was captured from the website (15,0,<address>,<value>,0).
# Ranges come from the website's parameter table; the controller is still the authority.
WRITABLE = {
    1: (20, 95),    # Temp. setpoint circuit 1 (range confirmed by user)
    3: (0, 80),     # DHW temp. setpoint
    4: (0, 13),     # Weather curve number: circuit 1 (0 = weather control off)
    5: (10, 30),    # Shift circuit 1
    8: (0, 5),      # Heating mode
    9: (0, 65535),  # Burner (0 = off, 65535 = on)
}
ERRORS = {1: "RT16 communication failure", 2: "Incompatible RT16 version", 4: "USB programmer version",
          8: "KCZ sensor failure", 16: "Feeder sensor failure", 32: "Boiler overheating",
          64: "Ignition failure", 128: "STB activated", 256: "No fuel", 512: "Feeder overheating",
          1024: "KCZ sensor below zero", 2048: "Feeder sensor below zero", 32768: "Internal controller error"}


class ApiError(Exception):
    """Communication or protocol failure; messages contain no response bodies."""


class AuthenticationError(ApiError):
    """Credentials rejected or session unavailable."""


class SessionExpired(ApiError):
    """Cloud session ended; a fresh login is expected to fix it."""


class GatewayBusy(ApiError):
    """Cloud answered, but the boiler gateway was busy or failed this read."""


class CommandError(ApiError):
    """Write result is uncertain or not confirmed. Do not resend automatically."""


def _build_context():
    """Mozilla roots from certifi plus the OS store; full verification stays on."""
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        context.load_default_certs()
    except ssl.SSLError:
        pass
    return context


def _verify_reason(exc):
    """Find OpenSSL's verification message inside a requests/urllib3 exception chain."""
    seen = set()
    stack = [exc]
    while stack:
        item = stack.pop()
        if item is None or id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, ssl.SSLCertVerificationError):
            return item.verify_message or str(item)
        stack.extend([getattr(item, "__cause__", None), getattr(item, "__context__", None),
                      getattr(item, "reason", None)])
        stack.extend(a for a in getattr(item, "args", ()) if isinstance(a, BaseException))
    return None


def _download_issuer(url):
    """Fetch an AIA caIssuers certificate (DER, PEM or PKCS#7). Returns PEM strings."""
    if urlparse(url).scheme not in {"http", "https"}:
        return []
    request = urllib.request.Request(url, headers={"User-Agent": "HomeAssistant-Klimosz"})
    with urllib.request.urlopen(request, timeout=10) as response:  # scheme checked above
        data = response.read(256 * 1024)
    if b"-----BEGIN CERTIFICATE-----" in data:
        return [c.public_bytes(serialization.Encoding.PEM).decode() for c in x509.load_pem_x509_certificates(data)]
    try:
        return [x509.load_der_x509_certificate(data).public_bytes(serialization.Encoding.PEM).decode()]
    except ValueError:
        return [c.public_bytes(serialization.Encoding.PEM).decode()
                for c in pkcs7.load_der_pkcs7_certificates(data)]


def _missing_intermediates(host):
    """Do what browsers do for servers that omit intermediates: follow AIA caIssuers.

    The downloaded certificates are only added as chain candidates; OpenSSL still
    has to build a valid, signed chain to a trusted root and check the host name.
    """
    leaf_pem = ssl.get_server_certificate((host, 443), timeout=10)
    cert = x509.load_pem_x509_certificate(leaf_pem.encode())
    found = []
    for _ in range(3):
        if cert.issuer == cert.subject:
            break
        try:
            aia = cert.extensions.get_extension_for_class(x509.AuthorityInformationAccess).value
        except x509.ExtensionNotFound:
            break
        urls = [d.access_location.value for d in aia
                if d.access_method == x509.oid.AuthorityInformationAccessOID.CA_ISSUERS]
        issuers = []
        for url in urls:
            try:
                issuers = _download_issuer(url)
            except Exception:  # try the next URL
                continue
            if issuers:
                break
        if not issuers:
            break
        found.extend(issuers)
        cert = x509.load_pem_x509_certificate(issuers[0].encode())
    return found


class SystemTLSAdapter(HTTPAdapter):
    """Own SSL context (no global ssl changes) that can learn missing intermediates."""

    def __init__(self):
        self._context = _build_context()
        self.repaired = set()
        super().__init__(max_retries=0)

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, pool = super().build_connection_pool_key_attributes(request, verify, cert)
        pool["ssl_context"] = self._context
        return host, pool

    def add_intermediates(self, host):
        """Returns True when new chain certificates were loaded for this host."""
        if host in self.repaired:
            return False
        self.repaired.add(host)
        pems = _missing_intermediates(host)
        if not pems:
            return False
        self._context.load_verify_locations(cadata="\n".join(pems))
        self.poolmanager.clear()
        return True


class Frames(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.password_form = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and attrs.get("type", "").lower() == "password":
            self.password_form = True
        if tag in {"iframe", "frame", "embed", "object"}:
            if src := attrs.get("src") or attrs.get("data"):
                self.urls.append(src)


def _short(value, limit=160):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit] + "..."


def _shape(value, depth=0):
    """Describe JSON structure (keys and list lengths) without values."""
    if depth > 5:
        return "..."
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_shape(v, depth + 1)}" for k, v in list(value.items())[:25]) + "}"
    if isinstance(value, list):
        return f"list[{len(value)}]" + (f"<{_shape(value[0], depth + 1)}>" if value and isinstance(value[0], (dict, list)) else "")
    return type(value).__name__


def temperature(value):
    """RT16 uses -32768 for unavailable sensors, not a real temperature."""
    if not isinstance(value, (int, float)) or value <= -9990:
        return None
    return round(value / 10, 1)


def decode(payload):
    try:
        reply = payload["list"][0]["reply"]
        main, params = reply["class15"], reply["params"]
        v, p = main["values"], params["values"]
        if params["from"] != 0 or params["ofclass"] != 15 or len(v) < 28 or len(p) < 16:
            raise ValueError
        if not all(isinstance(x, int) for x in [main["statMain"], main["typ"], v[2], p[9]]):
            raise ValueError
        error_bits = (v[0] & 65535) | ((v[1] & 65535) << 16)
        fan = v[24] if 0 <= v[24] <= 100 else None
        controller_state = BURNER.get((v[2] >> 8) & 7, "unknown")
        # The controller reports "support" also in economy mode (no flame, fan at 0 %,
        # waiting for the temperature to drop); the website does not distinguish it either.
        burner_state = "economy" if controller_state == "support" and fan == 0 else controller_state
        return {
            "connected": main["statMain"] != 0, "enabled": p[9] != 0,
            "controller_type": main["typ"], "controller_version": f"{main['tagMain'] >> 8}.{main['tagMain'] & 255}",
            "burner_state": burner_state, "controller_burner_state": controller_state,
            "operating_mode": MODES.get(p[8], "unknown"),
            "boiler_temperature": temperature(main["teKotla"]),
            "boiler_target": temperature(main["tekotlaWyl"]),
            "dhw_temperature": temperature(main["teCWU"]), "dhw_target": p[3] if p[3] >= 0 else None,
            "outside_temperature": temperature(reply["teZew"]),
            "return_temperature": temperature(v[22]), "feeder_temperature": temperature(v[16]),
            "flue_temperature": temperature(v[23]),
            "co1_temperature": temperature(v[5]), "co1_target": temperature(v[9]),
            "co2_temperature": temperature(v[6]), "co2_target": temperature(v[10]),
            "fan_output": fan,
            "feeder_on_time": (v[25] >> 8) & 255, "feeder_pause_time": v[25] & 255,
            "fuel_counter": v[12], "error_bits": error_bits,
            # Statistics are unsigned 16-bit counters (heater work time wraps at 65535 min).
            "heater_cycles": v[13] & 0xFFFF, "heater_work_time": v[14] & 0xFFFF,
            "burner_work_time": v[15] & 0xFFFF,
            "co1_setpoint": p[1], "dhw_setpoint": p[3], "co1_curve": p[4], "co1_shift": p[5],
            "params": list(p[:16]),
            "alarm": error_bits != 0,
            "alarms": [text for bit, text in ERRORS.items() if error_bits & bit],
            "updated_at": datetime.now(UTC),
        }
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ApiError(f"Unexpected status format ({type(exc).__name__}: {_short(exc)}); "
                       f"structure: {_shape(payload)}") from exc


class KlimoszClient:
    """All calls are synchronous and serialized; HA runs them in its executor."""

    def __init__(self, username, password):
        self._username, self._password = username, password
        self._session = requests.Session()
        self._tls = SystemTLSAdapter()
        self._session.mount("https://", self._tls)
        self._session.headers.update({"User-Agent": "HomeAssistant-Klimosz/0.1.9", "Cache-Control": "no-cache"})
        self._lock = threading.RLock()
        self._logged_in = False
        self.device_id = None
        self.device_model = "RT16-Pelet"
        self.gateway_software = None

    def _request(self, method, url, **kwargs):
        for _ in range(8):
            parsed = urlparse(url)
            if (parsed.scheme != "https" or parsed.hostname not in HOSTS or
                parsed.path not in PATHS or parsed.username or parsed.password):
                raise ApiError(f"Unexpected redirect destination {parsed.scheme}://{parsed.hostname}{parsed.path}")
            where = f"{method} {parsed.hostname}{parsed.path}"
            try:
                response = self._session.request(method, url, timeout=(10, 20), allow_redirects=False, **kwargs)
            except requests.exceptions.SSLError as exc:
                reason = _verify_reason(exc) or _short(exc)
                try:
                    repaired = self._tls.add_intermediates(parsed.hostname)
                except Exception as fix_exc:
                    reason += f"; intermediate lookup failed: {type(fix_exc).__name__}: {_short(fix_exc, 80)}"
                    repaired = False
                if repaired:
                    continue
                raise ApiError(f"TLS certificate check failed at {where}: {reason}") from exc
            except requests.exceptions.Timeout as exc:
                raise ApiError(f"Timeout at {where}") from exc
            except requests.RequestException as exc:
                raise ApiError(f"Connection failed at {where}: {type(exc).__name__}: {_short(exc)}") from exc
            if response.status_code >= 400:
                raise ApiError(f"HTTP {response.status_code} at {where}")
            if response.status_code not in {301, 302, 303, 307, 308}:
                return response
            target = urljoin(url, response.headers.get("Location", ""))
            if urlparse(target).path in EXPIRED_PATHS:
                self._logged_in = False
                raise SessionExpired(f"Session expired (redirect to {urlparse(target).path})")
            if urlparse(target).path == "/radixCmd":
                raise ApiError("Redirect to a control endpoint blocked")
            if method == "POST":
                if response.status_code in {301, 302, 303}:
                    method = "GET"
                    kwargs.pop("data", None)
                elif urlparse(target).netloc != parsed.netloc:
                    raise ApiError("Cross-origin POST redirect blocked")
            url = target
        raise ApiError("Too many redirects")

    def _json(self, response):
        text = response.text.strip()
        where = urlparse(response.url).path
        if text in {"expired", "no_logged_in"} or where in EXPIRED_PATHS | {"/sollogin"}:
            self._logged_in = False
            raise SessionExpired(f"Session expired ({where})")
        try:
            return json.loads(text)
        except ValueError as exc:
            raise ApiError(f"Non-JSON response from {where} (HTTP {response.status_code}, "
                           f"{len(text)} bytes): {_short(text)}") from exc

    def _login(self):
        self._logged_in = False
        self._session.cookies.clear()
        self._request("GET", WEB + "/sollogin")
        response = self._request("POST", WEB + "/sollogin", data={
            "login": self._username, "password": self._password, "Login": ""})
        parser = Frames()
        parser.feed(response.text)
        if parser.password_form:
            raise AuthenticationError("Login rejected")
        main = self._request("GET", WEB + "/solmain")
        queue = [(main.url, main.text, 0)]
        seen = set()
        while queue:
            base, html, depth = queue.pop(0)
            if depth >= 3:
                continue
            parser = Frames()
            parser.feed(html)
            for src in parser.urls:
                url = urljoin(base, src)
                parsed = urlparse(url)
                # The /solserwisdata iframe on WWW performs the required handoff.
                if url in seen or parsed.hostname not in HOSTS or parsed.path not in PATHS:
                    continue
                seen.add(url)
                child = self._request("GET", url)
                queue.append((child.url, child.text, depth + 1))
        panel_cookie = any(c.name == "solaccess" and c.domain.lstrip(".") in {"panel.i-klimosz.pl", "i-klimosz.pl"}
                           for c in self._session.cookies)
        if not panel_cookie:
            names = sorted(f"{c.name}@{c.domain}" for c in self._session.cookies)
            raise ApiError(f"Panel session was not established; visited {sorted(urlparse(u).path for u in seen)}, "
                           f"cookies {names}")
        box = self._json(self._request("GET", WEB + "/radixInfoEnt?info=boxinfo")).get("boxinfo", {})
        if not box.get("id"):
            raise ApiError("Gateway identity missing in boxinfo response")
        new_id = str(box["id"])
        if self.device_id is not None and self.device_id != new_id:
            raise ApiError("Selected gateway changed; control blocked")
        self.device_id = new_id
        self.gateway_software = box.get("software")
        self._logged_in = True

    def _status(self):
        for attempt in range(4):
            response = self._request("GET", PANEL + STATUS)
            text = response.text.strip()
            match = GATEWAY_FAILED.search(text)
            if match or text == "radix_is_busy":
                if attempt == 3:
                    raise GatewayBusy(f"Gateway did not answer ({match.group(1) if match else text})")
                time.sleep(3)
                continue
            data = decode(self._json(response))
            data.update({"device_id": self.device_id, "device_model": self.device_model,
                         "gateway_software": self.gateway_software})
            return data
        raise ApiError("Status unavailable")

    def fetch(self):
        """Read status. An expired session is renewed immediately; after any other
        failure except a busy gateway, the next call starts with a fresh login."""
        with self._lock:
            try:
                if not self._logged_in:
                    self._login()
                try:
                    return self._status()
                except SessionExpired:
                    self._login()
                    return self._status()
            except (AuthenticationError, GatewayBusy):
                raise
            except ApiError:
                self._logged_in = False
                raise

    def _fetch_retrying(self, attempts=3, delay=5):
        """Read-only, so safe to retry. Wrong credentials are not retried."""
        for attempt in range(attempts):
            try:
                return self.fetch()
            except AuthenticationError:
                raise
            except ApiError:
                if attempt == attempts - 1:
                    raise
                time.sleep(delay)

    def set_enabled(self, desired):
        return self._write(9, 65535 if desired else 0, lambda data: data["enabled"] == desired)

    def set_param(self, address, value):
        """Write one captured parameter and wait until the controller reports it."""
        if address not in WRITABLE or address == 9:
            raise ApiError(f"Parameter {address} is not a verified writable parameter")
        if isinstance(value, bool) or not isinstance(value, int):
            raise ApiError(f"Parameter {address} needs an integer value")
        low, high = WRITABLE[address]
        if not low <= value <= high:
            raise ApiError(f"Value {value} for parameter {address} is outside {low}..{high}")
        return self._write(address, value, lambda data: data["params"][address] == value)

    def _write(self, address, value, confirmed):
        with self._lock:
            before = self._fetch_retrying()
            if not before["connected"] or before["controller_type"] not in {2, 4}:
                raise ApiError("Controller unavailable or unsupported")
            if confirmed(before):
                return before
            # Same command format as captured from the website. Send once only.
            try:
                response = self._request("GET", PANEL + f"/radixCmd?cmd=21&params=15,0,{address},{value},0")
                ack = self._json(response)
                if ack.get("msghead", {}).get("cmdresult") != "ok":
                    raise CommandError("Control command not acknowledged; check state before retrying")
                deadline = time.monotonic() + 35
                while time.monotonic() < deadline:
                    time.sleep(4)
                    try:
                        after = self.fetch()
                    except AuthenticationError:
                        raise
                    except ApiError:
                        continue  # read-only check; keep polling until the deadline
                    if after["connected"] and confirmed(after):
                        return after
            except CommandError:
                raise
            except ApiError as exc:
                raise CommandError("Command outcome uncertain; check current state before retrying") from exc
            raise CommandError("Command not confirmed; check current state before retrying")

    def close(self):
        with self._lock:
            self._session.close()
