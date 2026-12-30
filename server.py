#!/usr/bin/env python3
# ENA4 koffiebar | versie: automatisch-v4.4-public.1
"""Local ENA 4 control using the paired jura-connect library and CLI."""
from __future__ import annotations

import argparse
import base64
import binascii
import errno
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
APP_VERSION = "automatisch-v4.4-public.1"
PRODUCTS = {"espresso", "coffee", "2x_espresso", "2x_coffee"}
STRENGTHS = {"mild", "normal", "strong"}
TEMPERATURES = {"low", "normal", "high"}
COOLDOWN = 90
BREWING_PAUSED = False  # Hardware verification scope is documented in README.md.
TEST_RECIPE = {"product": "coffee", "water": 70, "strength": "normal", "temperature": "normal"}


class Problem(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def configured_origin(value):
    if not value:
        return None
    parsed = urlsplit(value)
    # Accessing .port also validates the syntax and the numeric range.
    port = parsed.port
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
            or any(c in value for c in "\r\n")
            or "VUL_" in value or "JOUW_" in value):
        raise ValueError("ENA4_PUBLIC_ORIGIN moet het exacte webadres zijn, bijvoorbeeld http://192.0.2.10:8765")
    return f"{parsed.scheme}://{parsed.netloc}"


def load_web_password(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        password = path.read_text().strip()
    else:
        password = secrets.token_urlsafe(24)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(password + "\n")
    if len(password) < 12 or len(password) > 256 or any(c in password for c in "\r\n:"):
        raise ValueError("Het webwachtwoord moet 12–256 tekens bevatten, zonder dubbele punt of regeleinde.")
    return password


def validate_recipe(data):
    if not isinstance(data, dict):
        raise Problem("Ongeldige opdracht.", 400)
    if set(data) != {"request_id", "product", "water", "strength", "temperature"}:
        raise Problem("De opdracht bevat ontbrekende of onbekende velden.", 400)
    if not isinstance(data["request_id"], str) or not re.fullmatch(r"[a-zA-Z0-9-]{16,80}", data["request_id"]):
        raise Problem("Ongeldig opdrachtnummer.", 400)
    if not isinstance(data["product"], str) or data["product"] not in PRODUCTS:
        raise Problem("Kies espresso, koffie, dubbele espresso of dubbele koffie.", 400)
    if type(data["water"]) is not int or not 15 <= data["water"] <= 240 or data["water"] % 5:
        raise Problem("Kies 15–240 ml, in stappen van 5 ml.", 400)
    if data["product"].startswith("2x_"):
        if data["strength"] is not None:
            raise Problem("Voor dubbele bereidingen is geen aparte sterktekeuze beschikbaar.", 400)
    elif data["strength"] not in ("mild", "normal", "strong"):
        raise Problem("Ongeldige koffiesterkte.", 400)
    if data["temperature"] not in ("low", "normal", "high"):
        raise Problem("Ongeldige temperatuurstand.", 400)
    return data


def validate_cleaning(data):
    if (not isinstance(data, dict) or set(data) != {"request_id", "confirmation"}
            or not isinstance(data["request_id"], str)
            or not re.fullmatch(r"[a-zA-Z0-9-]{16,80}", data["request_id"])
            or data["confirmation"] != "start-cleaning"):
        raise Problem("Bevestig de voorbereiding voordat je de reiniging start.", 400)
    return data


def safe_status(value):
    if not isinstance(value, dict):
        raise Problem("De Jura gaf geen leesbare status terug.")
    result = {}
    for key in ("active_alerts", "errors", "info", "process", "blocked_products"):
        items = value.get(key)
        if not isinstance(items, list) or not all(isinstance(v, str) for v in items):
            raise Problem("De status van de Jura is onvolledig.")
        result[key] = items
    result["ready"] = ("coffee_ready" in result["info"] and not result["errors"]
                       and not result["process"] and not result["blocked_products"])
    result["checked_at"] = time.time()
    return result


class JuraSession:
    """Use the established library API on one connected client."""
    def __init__(self, name):
        self.name = name
        self.client = None
        self.trace = {}
        self.on_trace = None

    def __enter__(self):
        from jura_connect import CredentialStore, JuraClient, load_profile
        creds = CredentialStore().get(self.name)
        if creds is None:
            raise Problem("De opgeslagen koppeling ENA4 ontbreekt. Er is geen zetopdracht verstuurd.")
        host, port = creds.address, 51515
        if host.count(":") == 1:
            host, port_text = host.rsplit(":", 1)
            port = int(port_text)
        self.client = JuraClient(host, port=port, conn_id=creds.conn_id,
                                 auth_hash=creds.auth_hash, pin=creds.pin or "",
                                 profile=load_profile("EF1013"))
        try:
            result = self.client.connect(timeout=12)
            if result.state != "CORRECT":
                raise Problem("De Jura accepteerde de verbinding niet. Sluit J.O.E. af. Er is geen zetopdracht verstuurd.")
        except Exception:
            self.client.close()
            raise
        return self

    def status(self):
        return self.client.read_status(timeout=8).to_dict()

    def maintenance_read(self, command):
        readers = {"percent": self.client.read_maintenance_percent,
                   "counters": self.client.read_maintenance_counter}
        return readers[command](timeout=6).to_dict()

    def counters(self):
        return self.client.read_product_counters(timeout_per_page=6).to_dict()

    def start_cleaning(self):
        # Only the declared process start. Never accept/skip subsequent steps,
        # abort the process, reset a counter or automatically insert a tablet.
        return self.client.process_runner("cleaning").start(timeout=8)

    def brew(self, recipe):
        from jura_connect import run_named
        definition = self.client.resolve_product(recipe["product"])
        overrides = {"water_amount": recipe["water"], "temperature": recipe["temperature"]}
        arguments = [recipe["product"], f"water={recipe['water']}"]
        if recipe["strength"] is not None:
            overrides["coffee_strength"] = recipe["strength"]
            arguments.append(f"strength={recipe['strength']}")
        arguments.append(f"temp={recipe['temperature']}")
        encoded = definition.build_recipe_hex(overrides)
        self.trace = {"requested": {k: recipe[k] for k in ("product", "water", "strength", "temperature")},
                      "recipe_hex": encoded, "accepted": False, "completion_received": False,
                      "progress": [], "note": "actual/maximum zijn clientwaarden, geen gemeten milliliters."}
        self.publish_trace()
        reply = run_named(self.client, "brew", arguments,
                         timeout=12, allow_destructive=True).value
        if not isinstance(reply, str) or reply.strip().lower() != "@tp":
            return reply
        self.trace["accepted"] = True
        self.publish_trace()
        started = time.monotonic()

        def update(frame):
            values = frame.to_dict()
            event = {k: values.get(k) for k in ("state_code", "product", "quantity", "actual", "maximum", "percent", "complete")}
            event["elapsed_seconds"] = round(time.monotonic() - started, 2)
            self.trace["progress"].append(event)
            self.trace["progress"] = self.trace["progress"][-200:]
            if frame.is_complete and frame.product == recipe["product"]:
                self.trace["completion_received"] = True
            self.publish_trace()

        try:
            # Receive only: keep this connection until ENJOY or the deadline.
            # No retry, cancel, volume rewrite or other machine command here.
            if recipe["product"].startswith("2x_"):
                # ENJOY for a single sub-brew does not prove a double is done.
                # Repeated ENJOY frames must never be counted as extra cups.
                for frame in self.client.iter_progress(timeout=240):
                    update(frame)
                    if self.trace["completion_received"]:
                        break
            else:
                self.client.follow_progress(timeout=120, on_progress=update)
        except Exception as exc:
            self.trace["listen_error"] = type(exc).__name__
        self.trace["listening_finished"] = True
        self.publish_trace()
        return reply

    def publish_trace(self):
        if self.on_trace is not None:
            self.on_trace(self.trace)

    def __exit__(self, *_):
        if self.client is not None:
            self.client.close()


class DemoSession:
    def __enter__(self):
        return self

    def status(self):
        return {"active_alerts": ["coffee_ready"], "info": ["coffee_ready"], "errors": [], "process": [], "blocked_products": []}

    def brew(self, recipe):
        return "@tp"

    def maintenance_read(self, command):
        return {"cleaning": 0, "filter_change": 0, "descale": 0, "coffee_rinse": 0}

    def counters(self):
        return {"total": 0, "by_name": {"espresso": 0, "coffee": 0}}

    def start_cleaning(self):
        return "@tg:24"

    def __exit__(self, *_):
        pass


class Controller:
    def __init__(self, cli, name="ENA4", state_path=None, runner=None, demo=False, session_factory=None, test_mode=False):
        self.cli, self.name, self.demo = str(cli), name, demo
        self.runner = runner or subprocess.run
        self.session_factory = session_factory
        self.test_mode = test_mode
        self.test_consumed = False
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(state_path or ROOT / "requests.sqlite3"), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, created REAL, sent REAL, body TEXT, code INTEGER)")
        self.db.execute("CREATE TABLE IF NOT EXISTS cleaning_jobs (id TEXT PRIMARY KEY, created REAL, sent REAL, body TEXT, code INTEGER)")
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(jobs)")}
        for column in ("recipe", "trace"):
            if column not in columns:
                self.db.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT")
        self.db.commit()

    def execute(self, command, *args, destructive=False):
        if self.demo:
            if command == "status":
                return {"active_alerts": ["coffee_ready"], "info": ["coffee_ready"], "errors": [], "process": [], "blocked_products": []}
            if command == "brews":
                return {"total": 0, "by_name": {"espresso": 0, "coffee": 0}}
            if command in ("percent", "counters"):
                return {"cleaning": 0, "filter_change": 0, "descale": 0, "coffee_rinse": 0}
            return "@tp"
        argv = [self.cli, "command", "--name", self.name, "--machine-type", "EF1013",
                "--handshake-timeout", "8", "--cmd-timeout", "4", "--json"]
        if destructive:
            argv.append("--allow-destructive-commands")
        argv += [command, *args]
        try:
            completed = self.runner(argv, capture_output=True, text=True, timeout=100 if command == "brews" else 20)
        except subprocess.TimeoutExpired:
            raise Problem("Geen tijdig antwoord van de Jura. Sluit J.O.E. af en controleer de machine.") from None
        except OSError:
            raise Problem("De Jura-client kon niet starten. Controleer de Python-omgeving en ENA4_CLI; zie README.md.") from None
        if completed.returncode:
            # Do not send stdout/stderr to the browser: they may contain credentials.
            raise Problem("De Jura-client kon de opdracht niet afronden. Zet de Jura aan en sluit J.O.E. volledig af.")
        try:
            payload = json.loads(completed.stdout)
            if payload["name"] != command:
                raise ValueError()
            return payload["value"]
        except (ValueError, KeyError, TypeError):
            raise Problem("De Jura-client gaf een onverwacht antwoord. De opdracht wordt niet automatisch herhaald.") from None

    def _enter(self):
        if not self.lock.acquire(blocking=False):
            raise Problem("Er loopt al een opdracht. Wacht tot die is afgerond.", 409)

    def remaining(self):
        row = self.db.execute("SELECT MAX(sent) FROM (SELECT sent FROM jobs UNION ALL SELECT sent FROM cleaning_jobs)").fetchone()
        return max(0, int(COOLDOWN - (time.time() - row[0])) + 1) if row[0] else 0

    def status(self):
        self._enter()
        try:
            return {"status": safe_status(self.execute("status")), "cooldown": self.remaining(), "demo": self.demo,
                    "test_mode": self.test_mode, "test_available": self.test_mode and not self.test_consumed}
        finally:
            self.lock.release()

    def snapshot(self):
        """The complete, hardware-verified read sequence on ONE connection."""
        self._enter()
        stage = "verbinden"
        try:
            factory = self.session_factory or (DemoSession if self.demo else lambda: JuraSession(self.name))
            with factory() as session:
                stage = "status uitlezen"
                status = safe_status(session.status())
                stage = "bereidingstellers uitlezen"
                counters = session.counters()
                if (not isinstance(counters, dict) or type(counters.get("total")) is not int
                        or counters["total"] < 0 or not isinstance(counters.get("by_name"), dict)):
                    raise ValueError()
                safe_counters = {"total": counters["total"], "by_name": {
                    k: v for k, v in counters["by_name"].items()
                    if k in {"espresso", "coffee", "2x_espresso", "2x_coffee", "powderproduct"}
                    and type(v) is int and v >= 0}}
                maintenance = {}
                for command in ("percent", "counters"):
                    stage = "onderhoudsindicatoren uitlezen" if command == "percent" else "onderhoudstellers uitlezen"
                    values = session.maintenance_read(command)
                    if not isinstance(values, dict):
                        raise ValueError()
                    maintenance[command] = {k: v for k, v in values.items()
                        if k in {"cleaning", "filter_change", "descale", "coffee_rinse"}
                        and type(v) is int and v >= 0 and (command != "percent" or v <= 100)}
            checked_at = time.time()
            return {"status": status, "counters": {**safe_counters, "checked_at": checked_at, "demo": self.demo},
                    "maintenance": {**maintenance, "errors": {}, "checked_at": checked_at, "demo": self.demo},
                    "cooldown": self.remaining(), "demo": self.demo, "test_mode": self.test_mode,
                    "test_available": self.test_mode and not self.test_consumed, "version": APP_VERSION}
        except TimeoutError:
            raise Problem(f"Geen tijdig antwoord bij {stage}. De eerdere gegevens zijn niet bijgewerkt.") from None
        except Exception:
            raise Problem(f"De stap {stage} is mislukt. De eerdere gegevens zijn niet bijgewerkt.") from None
        finally:
            self.lock.release()

    def counters(self):
        self._enter()
        try:
            stage = "verbinden"
            try:
                factory = self.session_factory or (DemoSession if self.demo else lambda: JuraSession(self.name))
                with factory() as session:
                    stage = "bereidingstellers uitlezen"
                    value = session.counters()
            except TimeoutError:
                raise Problem(f"Geen tijdig antwoord bij {stage}. De eerdere tellers zijn niet bijgewerkt.") from None
            except Exception:
                raise Problem(f"De stap {stage} is mislukt. De eerdere tellers zijn niet bijgewerkt.") from None
            if not isinstance(value, dict) or type(value.get("total")) is not int or not isinstance(value.get("by_name"), dict):
                raise Problem("De Jura gaf geen leesbare tellers terug.")
            return {"total": value["total"], "by_name": {k: v for k, v in value["by_name"].items()
                    if k in {"espresso", "coffee", "2x_espresso", "2x_coffee", "powderproduct"} and type(v) is int},
                    "checked_at": time.time(), "demo": self.demo}
        finally:
            self.lock.release()

    def brew(self, data):
        recipe = validate_recipe(data)
        is_test = self.test_mode and all(recipe[k] == value for k, value in TEST_RECIPE.items())
        if self.test_mode and not is_test:
            raise Problem("In de testmodus is alleen koffie van 70 ml, middel, normale temperatuur toegestaan.", 409)
        if BREWING_PAUSED and not self.demo and not is_test:
            raise Problem("Koffiezetten is gepauzeerd: de afgegeven hoeveelheid wijkt af en moet eerst worden gecontroleerd.", 409)
        self._enter()
        try:
            existing = self.db.execute("SELECT body,code FROM jobs WHERE id=?", (recipe["request_id"],)).fetchone()
            if existing:
                if existing[0]:
                    return json.loads(existing[0]), existing[1]
                return {"error": "Deze opdracht is al verwerkt of de uitkomst is onzeker. Controleer de machine; er wordt niet opnieuw gezet."}, 409
            if self.test_mode and self.test_consumed:
                raise Problem("De eenmalige test is al verstuurd. De zetknoppen zijn weer gepauzeerd.", 409)
            remaining = self.remaining()
            if remaining:
                raise Problem(f"Wacht nog {remaining} seconden na de vorige zetopdracht.", 409)
            sent = False
            stage = "verbinden"
            try:
                factory = self.session_factory or (DemoSession if self.demo else lambda: JuraSession(self.name))
                with factory() as session:
                    stage = "statuscontrole"
                    status = safe_status(session.status())
                    if not status["ready"]:
                        raise Problem("De Jura meldt niet dat hij klaar is voor koffie. Controleer de machine en vernieuw de status.", 409)
                    # Durable record precedes the only actuating call, in this same connection.
                    safe_recipe = {k: recipe[k] for k in ("product", "water", "strength", "temperature")}
                    self.db.execute("INSERT INTO jobs(id,created,sent,recipe) VALUES(?,?,?,?)", (recipe["request_id"], time.time(), time.time(), json.dumps(safe_recipe)))
                    self.db.commit()
                    if self.test_mode:
                        self.test_consumed = True
                    if isinstance(session, JuraSession):
                        session.on_trace = lambda trace: self.save_trace(recipe["request_id"], trace)
                    sent = True
                    stage = "zetopdracht"
                    reply = session.brew(recipe)
                    if not isinstance(reply, str) or reply.strip().lower() != "@tp":
                        raise Problem("De machine gaf geen bekende bevestiging.")
                    completed = bool(getattr(session, "trace", {}).get("completion_received"))
                message = "Demonstratie: niets verstuurd." if self.demo else "De Jura heeft het einde van deze bereiding gemeld." if completed else "Opdracht geaccepteerd, maar geen eindmelding ontvangen. Controleer de machine."
                body, code = {"message": message, "outcome": "sent", "completed": completed,
                              "cooldown": COOLDOWN, "demo": self.demo}, 200
            except Exception as exc:
                # Never include exception text: a dependency may put credentials in it.
                reason = str(exc) if isinstance(exc, Problem) else f"Stap {stage} mislukt ({type(exc).__name__})."
                if not sent:
                    return {"error": reason + " Er is geen zetopdracht verstuurd.", "outcome": "not_sent"}, exc.status if isinstance(exc, Problem) else 503
                body, code = {"error": reason + " De uitkomst van de zetopdracht is onzeker. Controleer de Jura. Er wordt niet opnieuw geprobeerd.",
                              "outcome": "unknown", "cooldown": COOLDOWN}, 503
            self.db.execute("UPDATE jobs SET body=?,code=? WHERE id=?", (json.dumps(body), code, recipe["request_id"]))
            self.db.commit()
            return body, code
        finally:
            self.lock.release()

    def save_trace(self, request_id, trace):
        try:
            self.db.execute("UPDATE jobs SET trace=? WHERE id=?", (json.dumps(trace), request_id))
            self.db.commit()
        except sqlite3.Error:
            # A local logging failure must never interrupt the listening session.
            pass

    def last_brew(self):
        self._enter()
        try:
            row = self.db.execute("SELECT created,recipe,trace,body FROM jobs ORDER BY created DESC LIMIT 1").fetchone()
            if row is None:
                return {"available": False}
            return {"available": True, "created": row[0], "requested": json.loads(row[1]) if row[1] else None,
                    "trace": json.loads(row[2]) if row[2] else None, "result": json.loads(row[3]) if row[3] else None,
                    "note": "Oudere opdrachten bevatten geen recept- of voortgangsregistratie."}
        finally:
            self.lock.release()

    def maintenance(self):
        self._enter()
        try:
            values = {"percent": {}, "counters": {}}
            errors = {}
            factory = self.session_factory or (DemoSession if self.demo else lambda: JuraSession(self.name))
            try:
                # Read both banks on one connection instead of reconnecting
                # immediately between subprocesses. Never start a process or reset a counter.
                with factory() as session:
                    for command in ("percent", "counters"):
                        try:
                            result = session.maintenance_read(command)
                            if not isinstance(result, dict):
                                raise ValueError()
                            values[command] = {k: v for k, v in result.items()
                                               if k in {"cleaning", "filter_change", "descale", "coffee_rinse"}
                                               and type(v) is int and v >= 0
                                               and (command != "percent" or v <= 100)}
                        except Exception as exc:
                            # Dependency exception text may contain credentials.
                            errors[command] = ("Geen tijdig antwoord." if isinstance(exc, TimeoutError)
                                               else "Uitlezen mislukt.")
            except Exception:
                raise Problem("De onderhoudsverbinding met de Jura kon niet worden geopend. Controleer de koppeling en sluit J.O.E. af.") from None
            if len(errors) == 2:
                raise Problem("Onderhoud niet bijgewerkt. Indicatoren: " + errors["percent"]
                              + " Tellers: " + errors["counters"])
            return {**values, "errors": errors, "checked_at": time.time(), "demo": self.demo}
        finally:
            self.lock.release()

    def start_cleaning(self, data):
        request = validate_cleaning(data)
        if self.test_mode:
            raise Problem("Reiniging starten is niet beschikbaar in de eenmalige koffietest.", 409)
        self._enter()
        try:
            existing = self.db.execute("SELECT body,code FROM cleaning_jobs WHERE id=?", (request["request_id"],)).fetchone()
            if existing:
                if existing[0]:
                    return json.loads(existing[0]), existing[1]
                return {"error": "Dit reinigingsverzoek is al geregistreerd. De uitkomst is onzeker; controleer de machine. Het wordt niet herhaald.",
                        "outcome": "unknown", "cooldown": self.remaining()}, 409
            remaining = self.remaining()
            if remaining:
                raise Problem(f"Wacht nog {remaining} seconden na de vorige machineopdracht.", 409)
            sent = False
            try:
                factory = self.session_factory or (DemoSession if self.demo else lambda: JuraSession(self.name))
                with factory() as session:
                    status = safe_status(session.status())
                    if not status["ready"]:
                        raise Problem("De Jura meldt niet dat hij gereed is. Controleer de machine; de reiniging is niet gestart.", 409)
                    # Durable deduplication BEFORE the only actuating call.
                    self.db.execute("INSERT INTO cleaning_jobs(id,created,sent) VALUES(?,?,?)",
                                    (request["request_id"], time.time(), time.time()))
                    self.db.commit()
                    sent = True
                    reply = session.start_cleaning()
                    if not isinstance(reply, str) or not reply.strip().lower().startswith("@tg:24"):
                        raise Problem("Geen bekende startbevestiging ontvangen.")
                body, code = {"outcome": "sent", "accepted": True, "completed": False,
                              "message": ("Demonstratie: geen reinigingsopdracht verstuurd." if self.demo else
                                          "De Jura heeft de startopdracht geaccepteerd. Volg de reinigingsstappen op de machine. Dit is geen bevestiging dat de reiniging voltooid is."),
                              "cooldown": COOLDOWN, "demo": self.demo}, 200
            except Exception as exc:
                reason = str(exc) if isinstance(exc, Problem) else "De reinigingsopdracht kon niet worden afgerond."
                if not sent:
                    return {"error": reason + " Er is geen reinigingsopdracht verstuurd.", "outcome": "not_sent"}, exc.status if isinstance(exc, Problem) else 503
                body, code = {"error": reason + " Controleer de Jura: de start kan zijn uitgevoerd. Volg eventuele reinigingsstappen op de machine. Er wordt niet automatisch opnieuw gestart.",
                              "outcome": "unknown", "completed": False, "cooldown": COOLDOWN}, 503
            self.db.execute("UPDATE cleaning_jobs SET body=?,code=? WHERE id=?", (json.dumps(body), code, request["request_id"]))
            self.db.commit()
            return body, code
        finally:
            self.lock.release()

    def last_cleaning(self):
        self._enter()
        try:
            row = self.db.execute("SELECT created,body FROM cleaning_jobs ORDER BY created DESC LIMIT 1").fetchone()
            if row is None:
                return {"available": False}
            result = json.loads(row[1]) if row[1] else {"outcome": "unknown", "completed": False,
                        "error": "Een eerder startverzoek heeft geen opgeslagen antwoord. Controleer de machine; het wordt niet herhaald."}
            return {"available": True, "created": row[0], "result": result, "cooldown": self.remaining()}
        finally:
            self.lock.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "ENA4-local"

    def log_message(self, fmt, *args):
        pass  # No requests or credentials logged.

    def authorized(self, mutation=False):
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        origins = {"http://" + h for h in hosts}
        public_origin = getattr(self.server, "public_origin", None)
        if public_origin:
            hosts.add(urlsplit(public_origin).netloc)
            origins.add(public_origin)
        if self.headers.get("Host") not in hosts:
            raise Problem("Open de website via het ingestelde webadres.", 403)
        password = getattr(self.server, "web_password", None)
        if password is not None:
            header = self.headers.get("Authorization", "")
            try:
                if not header.startswith("Basic "):
                    raise ValueError()
                username, separator, supplied = base64.b64decode(header[6:], validate=True).partition(b":")
                valid = separator and secrets.compare_digest(username, b"ena4") and secrets.compare_digest(supplied, password.encode())
            except (ValueError, binascii.Error):
                valid = False
            if not valid:
                raise Problem("Meld je aan met de gebruikersnaam ena4 en je webwachtwoord.", 401)
        origin = self.headers.get("Origin")
        if origin is not None and origin not in origins:
            raise Problem("Deze website mag de Jura niet bedienen.", 403)
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise Problem("Deze website mag de Jura niet bedienen.", 403)
        if mutation and origin is None:
            raise Problem("Een lokale browserpagina is vereist.", 403)
        if self.path.startswith("/api/") and not secrets.compare_digest(self.headers.get("X-ENA4-Token", ""), self.server.token):
            raise Problem("Vernieuw de pagina om opnieuw te verbinden.", 403)

    def respond(self, code, body, content_type="application/json; charset=utf-8"):
        data = json.dumps(body, ensure_ascii=False).encode() if content_type.startswith("application/json") else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if code == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="ENA4 koffiebar", charset="UTF-8"')
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        try:
            if self.path == "/healthz":
                self.respond(200, {"ok": True})
                return
            self.authorized()
            if self.path in ("/", "/index.html"):
                page = (ROOT / "index.html").read_text().replace("__ENA4_TOKEN__", self.server.token)
                page = page.replace("__ENA4_VERSION__", APP_VERSION)
                self.respond(200, page.encode(), "text/html; charset=utf-8")
            elif self.path == "/app.js":
                self.respond(200, (ROOT / "app.js").read_bytes(), "text/javascript; charset=utf-8")
            elif self.path == "/api/status":
                self.respond(200, self.server.controller.status())
            elif self.path == "/api/snapshot":
                self.respond(200, self.server.controller.snapshot())
            elif self.path == "/api/counters":
                self.respond(200, self.server.controller.counters())
            elif self.path == "/api/maintenance":
                self.respond(200, self.server.controller.maintenance())
            elif self.path == "/api/last-brew":
                self.respond(200, self.server.controller.last_brew())
            elif self.path == "/api/last-cleaning":
                self.respond(200, self.server.controller.last_cleaning())
            elif self.path == "/favicon.ico":
                self.respond(204, b"", "image/x-icon")
            else:
                raise Problem("Niet gevonden.", 404)
        except Problem as exc:
            self.respond(exc.status, {"error": str(exc)})

    def do_POST(self):
        try:
            self.authorized(mutation=True)
            if self.path not in {"/api/brew", "/api/start-cleaning"}:
                raise Problem("Niet gevonden.", 404)
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise Problem("JSON vereist.", 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 2048:
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeError):
                raise Problem("Ongeldige opdracht.", 400) from None
            body, code = (self.server.controller.brew(data) if self.path == "/api/brew"
                          else self.server.controller.start_cleaning(data))
            self.respond(code, body)
        except Problem as exc:
            self.respond(exc.status, {"error": str(exc), "outcome": "not_sent"})


def main():
    parser = argparse.ArgumentParser(description="ENA 4 lokale koffiebediening")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--demo", action="store_true", help="Test zonder verbinding met de Jura")
    parser.add_argument("--test-70", action="store_true", help="Sta één koffie toe: 70 ml, middel, normale temperatuur")
    parser.add_argument("--host", default=os.environ.get("ENA4_HOST", "127.0.0.1"))
    parser.add_argument("--data-dir", default=os.environ.get("ENA4_DATA_DIR", str(ROOT)))
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Kies een poort tussen 1024 en 65535.")
    cli = Path(os.environ.get("ENA4_CLI", shutil.which("jura-connect") or str(ROOT / ".venv/bin/jura-connect")))
    if not args.demo and not cli.is_file():
        parser.error("jura-connect ontbreekt. Activeer .venv of stel ENA4_CLI in. Zie README.md.")
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        public_origin = configured_origin(os.environ.get("ENA4_PUBLIC_ORIGIN", ""))
        require_auth = os.environ.get("ENA4_REQUIRE_AUTH", "0") == "1"
        if args.host not in {"127.0.0.1", "localhost", "::1"} and (not require_auth or not public_origin):
            parser.error("Netwerkbediening vereist ENA4_REQUIRE_AUTH=1 en ENA4_PUBLIC_ORIGIN.")
        password = load_web_password(os.environ.get("ENA4_PASSWORD_FILE", str(data_dir / "web-password"))) if require_auth else None
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    controller = Controller(cli, name="ENA4", demo=args.demo, test_mode=args.test_70,
                            state_path=data_dir / ("demo-requests.sqlite3" if args.demo else "requests.sqlite3"))
    try:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as exc:
        advice = "Probeer --port 8766." if exc.errno == errno.EADDRINUSE else "Start de toepassing rechtstreeks in Terminal op je Mac."
        raise SystemExit(f"De lokale webserver kon niet starten ({exc}). {advice}") from None
    server.controller, server.token = controller, secrets.token_urlsafe(32)
    server.public_origin, server.web_password = public_origin, password
    server.daemon_threads = True
    print(f"\nENA 4 {'DEMO — geen machinebediening' if args.demo else 'koffiebediening'}\nOpen {public_origin or f'http://127.0.0.1:{args.port}'}\nSluit J.O.E. volledig af. Stop met Ctrl+C.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nWebserver gestopt.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
