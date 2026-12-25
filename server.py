import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("RIFA_DATA_DIR", ROOT / "data"))
DATA_FILE = DATA_DIR / "rifa.json"
ADMIN_PASSWORD = os.environ.get("RIFA_ADMIN_PASSWORD", "")
WHATSAPP_NUMBER = "5493884963424"
TICKET_PRICE = 4000
TICKET_COUNT = 500
DRAW_DATE = "2027-01-15"
STATUSES = ("Disponible", "Asignado", "Reservado", "Vendido", "Pagado")
COOKIE_NAME = "pomelos_admin"
SESSION_SECONDS = 8 * 60 * 60
MAX_REQUEST_BYTES = 64 * 1024
STATIC_FILES = {
    "index.html",
    "rifa.html",
    "rifa.css",
    "rifa.js",
    "admin.html",
    "admin.css",
    "admin.js",
    "print.css",
    "print.js",
}

if len(ADMIN_PASSWORD) < 16:
    raise RuntimeError("Configurá RIFA_ADMIN_PASSWORD con al menos 16 caracteres antes de iniciar.")

password_digest = hashlib.sha256(ADMIN_PASSWORD.encode("utf-8")).digest()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_seller_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 260_000)
    return f"pbkdf2_sha256$260000${salt.hex()}${digest.hex()}"


def verify_seller_password(password, encoded):
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def blank_ticket(number):
    return {
        "number": f"{number:03d}",
        "status": "Disponible",
        "name": "",
        "surname": "",
        "phone": "",
        "soldAt": "",
        "proof": "",
        "seller": "",
        "sellerId": "",
        "sellerName": "",
        "notes": "",
        "createdAt": "",
        "updatedAt": "",
        "allocationId": "",
        "allocationRange": "",
        "allocatedAt": "",
    }


def initial_state():
    return {
        "schemaVersion": 3,
        "updatedAt": now_iso(),
        "tickets": [blank_ticket(number) for number in range(1, TICKET_COUNT + 1)],
        "conflicts": [],
        "sellers": [],
        "allocations": [],
    }


class TicketStore:
    def __init__(self):
        self.lock = threading.RLock()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if not DATA_FILE.exists():
            self.write(initial_state())
        data = self.read()
        if data["schemaVersion"] < 3:
            data["schemaVersion"] = 3
            data.setdefault("sellers", [])
            data.setdefault("allocations", [])
            for ticket in data["tickets"]:
                ticket.setdefault("sellerId", "")
                ticket.setdefault("sellerName", ticket.get("seller", ""))
                ticket.setdefault("allocationId", "")
                ticket.setdefault("allocationRange", "")
                ticket.setdefault("allocatedAt", "")
            self.write(data)

    def read(self):
        try:
            with DATA_FILE.open("r", encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, json.JSONDecodeError) as error:
            raise RuntimeError("No se pudo leer el archivo de la rifa; no se modificaron los datos.") from error
        if not isinstance(data, dict):
            raise RuntimeError("El archivo de la rifa no tiene el formato esperado.")
        tickets = data.get("tickets")
        if "conflicts" not in data:
            data["conflicts"] = []
        if data.get("schemaVersion") == 1:
            data["sellers"] = []
            for ticket in tickets or []:
                if isinstance(ticket, dict):
                    ticket.setdefault("sellerId", "")
                    ticket.setdefault("sellerName", ticket.get("seller", ""))
        elif "sellers" not in data:
            data["sellers"] = []
        if "allocations" not in data:
            data["allocations"] = []
        if isinstance(tickets, list):
            for ticket in tickets:
                if isinstance(ticket, dict):
                    ticket.setdefault("sellerId", "")
                    ticket.setdefault("sellerName", ticket.get("seller", ""))
                    ticket.setdefault("allocationId", "")
                    ticket.setdefault("allocationRange", "")
                    ticket.setdefault("allocatedAt", "")
        if (
            data.get("schemaVersion") not in (1, 2, 3)
            or not isinstance(tickets, list)
            or len(tickets) != TICKET_COUNT
            or any(not isinstance(ticket, dict) for ticket in tickets)
            or [ticket.get("number") for ticket in tickets]
            != [f"{number:03d}" for number in range(1, TICKET_COUNT + 1)]
            or any(not isinstance(ticket, dict) or ticket.get("status") not in STATUSES for ticket in tickets)
            or not isinstance(data["conflicts"], list)
            or not isinstance(data["sellers"], list)
            or not isinstance(data["allocations"], list)
        ):
            raise RuntimeError("El archivo de la rifa no tiene el formato esperado; no se modificaron los datos.")
        if data["schemaVersion"] >= 2:
            seller_ids = set()
            for seller in data["sellers"]:
                if (
                    not isinstance(seller, dict)
                    or not isinstance(seller.get("id"), str)
                    or seller["id"] in seller_ids
                    or not isinstance(seller.get("name"), str)
                    or not isinstance(seller.get("phone"), str)
                    or not isinstance(seller.get("passwordHash"), str)
                    or not isinstance(seller.get("active"), bool)
                ):
                    raise RuntimeError("El archivo de vendedores no tiene el formato esperado.")
                seller_ids.add(seller["id"])
        if data["schemaVersion"] == 3:
            for allocation in data["allocations"]:
                if (
                    not isinstance(allocation, dict)
                    or not isinstance(allocation.get("id"), str)
                    or not isinstance(allocation.get("sellerId"), str)
                    or not isinstance(allocation.get("sellerName"), str)
                    or not isinstance(allocation.get("start"), str)
                    or not re.fullmatch(r"\d{3}", allocation["start"])
                    or not isinstance(allocation.get("end"), str)
                    or not re.fullmatch(r"\d{3}", allocation["end"])
                    or not isinstance(allocation.get("numbers"), list)
                    or any(
                        not isinstance(number, str) or not re.fullmatch(r"\d{3}", number)
                        for number in allocation["numbers"]
                    )
                    or not isinstance(allocation.get("returnedNumbers"), list)
                    or any(
                        not isinstance(number, str) or not re.fullmatch(r"\d{3}", number)
                        for number in allocation["returnedNumbers"]
                    )
                ):
                    raise RuntimeError("El historial de rangos no tiene el formato esperado.")
                if allocation.get("type") == "flyer-packet":
                    print_order = allocation.get("printOrder")
                    if (
                        allocation.get("pageSize") != 20
                        or not isinstance(print_order, list)
                        or len(print_order) != TICKET_COUNT
                        or any(
                            not isinstance(number, str) or not re.fullmatch(r"\d{3}", number)
                            for number in print_order
                        )
                        or len(set(print_order)) != TICKET_COUNT
                        or set(print_order) != set(allocation["numbers"])
                    ):
                        raise RuntimeError("El orden de impresión del paquete no tiene el formato esperado.")
        return data

    def write(self, data):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=DATA_DIR, prefix=".rifa-", suffix=".tmp", delete=False
            ) as file:
                temporary_path = Path(file.name)
                json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary_path, DATA_FILE)
        except OSError:
            if temporary_path and temporary_path.exists():
                try:
                    temporary_path.unlink()
                except OSError:
                    pass
            raise

    def snapshot(self):
        with self.lock:
            return self.read()

    def update(self, operation):
        with self.lock:
            data = self.read()
            result = operation(data)
            data["updatedAt"] = now_iso()
            self.write(data)
            return result

    def add_conflict(self, conflict):
        with self.lock:
            data = self.read()
            data["conflicts"].append(conflict)
            data["conflicts"] = data["conflicts"][-500:]
            data["updatedAt"] = now_iso()
            self.write(data)

    def acknowledge_conflict(self, conflict_id):
        def acknowledge(data):
            conflict = next((item for item in data["conflicts"] if item.get("id") == conflict_id), None)
            if not conflict:
                raise RequestError(404, "No se encontró ese aviso.")
            conflict["acknowledgedAt"] = now_iso()
            return conflict

        return self.update(acknowledge)


class ReservationOrder:
    def __init__(self):
        self.condition = threading.Condition()
        self.assigned = 0
        self.current = 0
        self.completed = set()

    def register(self):
        with self.condition:
            sequence = self.assigned
            self.assigned += 1
            return sequence

    def wait_turn(self, sequence):
        with self.condition:
            while sequence != self.current:
                self.condition.wait()

    def finish(self, sequence):
        with self.condition:
            if sequence < self.current or sequence in self.completed:
                return
            self.completed.add(sequence)
            while self.current in self.completed:
                self.completed.remove(self.current)
                self.current += 1
            self.condition.notify_all()


store = TicketStore()
reservation_order = ReservationOrder()
sessions = {}
login_attempts = {}
sessions_lock = threading.Lock()


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    server_version = "PomelosRifa/1.0"

    def log_message(self, format_string, *args):
        if self.path.startswith("/api/"):
            return
        super().log_message(format_string, *args)

    def send_json(self, status, payload, extra_headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        if extra_headers:
            for name, value in extra_headers:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise RequestError(400, "Solicitud inválida.") from error
        if length < 1 or length > MAX_REQUEST_BYTES:
            raise RequestError(413 if length > MAX_REQUEST_BYTES else 400, "El formulario no es válido.")
        try:
            payload = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RequestError(400, "El formulario debe contener datos válidos.") from error
        if not isinstance(payload, dict):
            raise RequestError(400, "El formulario debe contener datos válidos.")
        return payload

    def handle_api(self, method, path, reservation_sequence=None):
        if method == "GET" and path == "/api/public/state":
            data = store.snapshot()
            return self.send_json(
                200,
                {
                    "price": TICKET_PRICE,
                    "drawDate": DRAW_DATE,
                    "whatsapp": WHATSAPP_NUMBER,
                    "tickets": [{"number": t["number"], "status": t["status"]} for t in data["tickets"]],
                    "sellers": [
                        {"id": seller["id"], "name": seller["name"]}
                        for seller in data["sellers"]
                        if seller["active"]
                    ],
                    "updatedAt": data["updatedAt"],
                },
            )

        if method == "POST" and path == "/api/reservations":
            return self.create_reservation(self.read_json(), reservation_sequence)

        if method == "POST" and path == "/api/login":
            return self.login(self.read_json())

        if method == "POST" and path == "/api/logout":
            self.require_authenticated()
            with sessions_lock:
                sessions.pop(self.get_session_id(), None)
            return self.send_json(
                200,
                {"ok": True},
                [("Set-Cookie", f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
                 + ("; Secure" if os.environ.get("RENDER") else ""))],
            )

        if method == "GET" and path == "/api/session":
            session = self.get_session()
            return self.send_json(
                200,
                {
                    "authenticated": session is not None,
                    "role": session["role"] if session else "",
                    "sellerId": session["seller_id"] if session else "",
                },
            )

        if method == "GET" and path == "/api/admin/tickets":
            self.require_admin()
            return self.send_json(200, {"tickets": store.snapshot()["tickets"]})

        if method == "GET" and path == "/api/seller/tickets":
            session = self.require_seller()
            data = store.snapshot()
            return self.send_json(
                200,
                {
                    "tickets": [
                        ticket for ticket in data["tickets"] if ticket.get("sellerId") == session["seller_id"]
                    ]
                },
            )

        if method == "GET" and path == "/api/admin/sellers":
            self.require_admin()
            sellers = store.snapshot()["sellers"]
            return self.send_json(200, {"sellers": [self.public_seller(seller) for seller in sellers]})

        if method == "POST" and path == "/api/admin/sellers":
            self.require_admin()
            return self.create_seller(self.read_json())

        match = re.fullmatch(r"/api/admin/sellers/([A-Za-z0-9_-]+)", path)
        if method == "PATCH" and match:
            self.require_admin()
            return self.update_seller(match.group(1), self.read_json())

        if method == "POST" and path == "/api/admin/allocations/preview":
            self.require_admin()
            return self.preview_allocation(self.read_json())

        if method == "POST" and path == "/api/admin/allocations":
            self.require_admin()
            return self.create_allocation(self.read_json())

        if method == "POST" and path == "/api/admin/allocations/random-packet/preview":
            self.require_admin()
            return self.preview_random_packet(self.read_json())

        if method == "POST" and path == "/api/admin/allocations/random-packet":
            self.require_admin()
            return self.create_random_packet(self.read_json())

        if method == "GET" and path == "/api/admin/allocations":
            self.require_admin()
            return self.list_allocations()

        match = re.fullmatch(r"/api/admin/allocations/([A-Za-z0-9_-]+)/print", path)
        if method == "GET" and match:
            self.require_admin()
            return self.print_allocation(match.group(1))

        match = re.fullmatch(r"/api/admin/allocations/([A-Za-z0-9_-]+)/release", path)
        if method == "POST" and match:
            self.require_admin()
            return self.release_allocation(match.group(1))

        if method == "GET" and path == "/api/admin/conflicts":
            self.require_admin()
            return self.send_json(200, {"conflicts": store.snapshot()["conflicts"]})

        match = re.fullmatch(r"/api/admin/conflicts/([A-Za-z0-9_-]+)", path)
        if method == "PATCH" and match:
            self.require_admin()
            return self.acknowledge_conflict(match.group(1))

        match = re.fullmatch(r"/api/admin/tickets/(\d{3})", path)
        if method == "PATCH" and match:
            session = self.require_authenticated()
            return self.update_ticket(match.group(1), self.read_json(), session)

        match = re.fullmatch(r"/api/seller/tickets/(\d{3})", path)
        if method == "PATCH" and match:
            session = self.require_seller()
            return self.update_ticket(match.group(1), self.read_json(), session)

        if path.startswith("/api/"):
            raise RequestError(404, "No se encontró esa ruta.")
        return False

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        path = unquote(urlsplit(self.path).path)
        if path != "/api/reservations":
            self.dispatch("POST")
            return
        sequence = reservation_order.register()
        try:
            self.dispatch("POST", sequence)
        finally:
            reservation_order.finish(sequence)

    def do_PATCH(self):
        self.dispatch("PATCH")

    def dispatch(self, method, reservation_sequence=None):
        path = unquote(urlsplit(self.path).path)
        try:
            if path == "/healthz" and method == "GET":
                return self.send_json(200, {"ok": True})
            api_result = self.handle_api(method, path, reservation_sequence)
            if api_result is not False:
                return
            if method != "GET":
                raise RequestError(405, "Método no permitido.")
            self.serve_static(path)
        except RequestError as error:
            self.send_json(error.status, {"error": str(error)})
        except (OSError, RuntimeError) as error:
            print(f"Error procesando {method} {path}: {error}", flush=True)
            self.send_json(500, {"error": "No se pudo completar la operación. Intentá nuevamente."})

    def serve_static(self, path):
        relative = "index.html" if path == "/" else path.lstrip("/")
        is_image = relative.startswith("img/") and Path(relative).name != ""
        if relative not in STATIC_FILES and not is_image:
            raise RequestError(404, "No se encontró esa página.")
        file_path = (ROOT / relative).resolve()
        try:
            file_path.relative_to(ROOT / "img" if is_image else ROOT)
        except ValueError as error:
            raise RequestError(404, "No se encontró esa página.") from error
        if not file_path.is_file():
            raise RequestError(404, "No se encontró ese archivo.")
        content = file_path.read_bytes()
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        if file_path.suffix in (".html", ".js", ".css"):
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def create_reservation(self, payload, reservation_sequence):
        numbers = payload.get("numbers")
        seller_id = payload.get("sellerId")
        name = self.clean_text(payload.get("name"), "Nombre", 80)
        surname = self.clean_text(payload.get("surname"), "Apellido", 80)
        phone = self.clean_text(payload.get("phone"), "Teléfono", 30)
        digits = re.sub(r"\D", "", phone)
        if len(digits) < 8:
            raise RequestError(400, "Ingresá un teléfono válido con característica.")
        if not isinstance(seller_id, str) or not seller_id:
            raise RequestError(400, "Elegí un vendedor.")
        if (
            not isinstance(numbers, list)
            or not numbers
            or len(numbers) > TICKET_COUNT
            or any(
                not isinstance(number, str)
                or not re.fullmatch(r"\d{3}", number)
                or not 1 <= int(number) <= TICKET_COUNT
                for number in numbers
            )
            or len(set(numbers)) != len(numbers)
        ):
            raise RequestError(400, "Elegí al menos un número válido, sin repetir.")

        unavailable_numbers = []
        selected_seller = []

        def reserve(data):
            seller = next(
                (item for item in data["sellers"] if item["id"] == seller_id and item["active"]),
                None,
            )
            if not seller:
                raise RequestError(400, "Ese vendedor ya no está disponible. Actualizá la página.")
            by_number = {ticket["number"]: ticket for ticket in data["tickets"]}
            unavailable = [number for number in numbers if by_number[number]["status"] != "Disponible"]
            if unavailable:
                unavailable_numbers.extend(unavailable)
                raise RequestError(409, "Algunos números ya no están disponibles.")
            timestamp = now_iso()
            for number in numbers:
                ticket = by_number[number]
                ticket.update(
                    {
                        "status": "Reservado",
                        "name": name,
                        "surname": surname,
                        "phone": phone,
                        "sellerId": seller["id"],
                        "sellerName": seller["name"],
                        "seller": seller["name"],
                        "createdAt": timestamp,
                        "updatedAt": timestamp,
                    }
                )
            selected_seller.append(seller)
            return sorted(numbers)

        reservation_order.wait_turn(reservation_sequence)
        try:
            reserved_numbers = store.update(reserve)
        except RequestError as error:
            if error.status == 409:
                store.add_conflict(
                    {
                        "id": secrets.token_urlsafe(12),
                        "createdAt": now_iso(),
                        "name": name,
                        "surname": surname,
                        "phone": phone,
                        "sellerId": seller_id,
                        "sellerName": selected_seller[0]["name"] if selected_seller else "",
                        "requestedNumbers": sorted(numbers, key=int),
                        "unavailableNumbers": sorted(unavailable_numbers, key=int),
                        "acknowledgedAt": "",
                    }
                )
                raise RequestError(
                    409,
                    "Algunos números ya no están disponibles: "
                    + ", ".join(sorted(unavailable_numbers, key=int))
                    + ". Actualizá la grilla y elegí otros.",
                ) from error
            raise
        text = (
            f"Hola, soy {name} {surname}. Quiero confirmar la reserva de los números "
            + ", ".join(reserved_numbers)
            + f" de la Gran Rifa Verano 2027. Mi teléfono es {phone}."
        )
        seller_phone = re.sub(r"\D", "", selected_seller[0]["phone"])
        return self.send_json(
            201,
            {
                "numbers": reserved_numbers,
                "amount": len(reserved_numbers) * TICKET_PRICE,
                "sellerName": selected_seller[0]["name"],
                "whatsappUrl": f"https://wa.me/{seller_phone}?text={quote(text)}",
            },
        )

    @staticmethod
    def clean_text(value, label, maximum):
        if not isinstance(value, str):
            raise RequestError(400, f"Completá el campo {label.lower()}.")
        cleaned = " ".join(value.strip().split())
        if not cleaned or len(cleaned) > maximum:
            raise RequestError(400, f"Revisá el campo {label.lower()}.")
        return cleaned

    def get_session_id(self):
        cookie = self.headers.get("Cookie", "")
        for item in cookie.split(";"):
            name, separator, value = item.strip().partition("=")
            if separator and name == COOKIE_NAME:
                return value
        return ""

    def get_session(self):
        session_id = self.get_session_id()
        now = time.time()
        with sessions_lock:
            session = sessions.get(session_id)
            if session and session["expires_at"] > now:
                if session["role"] == "seller":
                    data = store.snapshot()
                    seller = next(
                        (item for item in data["sellers"] if item["id"] == session["seller_id"]),
                        None,
                    )
                    if not seller or not seller["active"]:
                        sessions.pop(session_id, None)
                        return None
                return session
            sessions.pop(session_id, None)
            return None

    def require_authenticated(self):
        session = self.get_session()
        if not session:
            raise RequestError(401, "La sesión venció. Iniciá sesión nuevamente.")
        return session

    def require_admin(self):
        session = self.require_authenticated()
        if session["role"] != "admin":
            raise RequestError(403, "Esta acción está reservada para administración.")
        return session

    def require_seller(self):
        session = self.require_authenticated()
        if session["role"] != "seller":
            raise RequestError(403, "Esta acción está reservada para vendedores.")
        return session

    @staticmethod
    def public_seller(seller):
        return {
            "id": seller["id"],
            "name": seller["name"],
            "phone": seller["phone"],
            "active": seller["active"],
        }

    def login(self, payload):
        address = self.client_address[0]
        now = time.time()
        role = payload.get("role")
        password = payload.get("password")
        with sessions_lock:
            attempts = [timestamp for timestamp in login_attempts.get(address, []) if timestamp > now - 900]
            if len(attempts) >= 5:
                login_attempts[address] = attempts
                raise RequestError(429, "Demasiados intentos. Esperá 15 minutos antes de volver a probar.")
            seller_id = ""
            if role == "admin":
                valid = isinstance(password, str) and hmac.compare_digest(
                    hashlib.sha256(password.encode("utf-8")).digest(), password_digest
                )
            elif role == "seller":
                seller_id = payload.get("sellerId", "")
                seller = next(
                    (
                        item
                        for item in store.snapshot()["sellers"]
                        if item["id"] == seller_id and item["active"]
                    ),
                    None,
                )
                valid = bool(
                    seller
                    and isinstance(password, str)
                    and verify_seller_password(password, seller["passwordHash"])
                )
            else:
                valid = False
            if not valid:
                attempts.append(now)
                login_attempts[address] = attempts
                raise RequestError(401, "Contraseña incorrecta.")
            login_attempts.pop(address, None)
            session_id = secrets.token_urlsafe(32)
            sessions[session_id] = {
                "expires_at": now + SESSION_SECONDS,
                "role": role,
                "seller_id": seller_id,
            }
        cookie = (
            f"{COOKIE_NAME}={session_id}; Path=/; HttpOnly; SameSite=Strict; "
            f"Max-Age={SESSION_SECONDS}"
        )
        if os.environ.get("RENDER"):
            cookie += "; Secure"
        return self.send_json(200, {"ok": True}, [("Set-Cookie", cookie)])

    def update_ticket(self, number, payload, session):
        if not re.fullmatch(r"\d{3}", number) or not 1 <= int(number) <= TICKET_COUNT:
            raise RequestError(404, "No existe ese número.")
        allowed = {"status", "name", "surname", "phone", "soldAt", "proof", "sellerId", "notes"}
        if not payload or any(key not in allowed for key in payload):
            raise RequestError(400, "Los datos del número no son válidos.")
        if session["role"] == "seller" and "sellerId" in payload:
            raise RequestError(403, "Los vendedores no pueden reasignar números.")
        if session["role"] == "seller" and payload.get("status") == "Disponible":
            raise RequestError(403, "Pedile a administración que devuelva el número a disponibilidad.")
        updates = {}
        for key, value in payload.items():
            if key == "status":
                if not isinstance(value, str) or value not in STATUSES:
                    raise RequestError(400, "Elegí un estado válido.")
                updates[key] = value
            elif key == "sellerId":
                if not isinstance(value, str):
                    raise RequestError(400, "Elegí un vendedor válido.")
                updates[key] = value
            elif key == "soldAt":
                if not isinstance(value, str) or (value and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)):
                    raise RequestError(400, "La fecha de venta no es válida.")
                updates[key] = value
            else:
                if not isinstance(value, str) or len(value) > 250:
                    raise RequestError(400, "Uno de los campos supera el máximo permitido.")
                updates[key] = value.strip()
        if updates.get("phone"):
            digits = re.sub(r"\D", "", updates["phone"])
            if len(digits) < 8:
                raise RequestError(400, "Ingresá un teléfono válido con característica.")

        def apply(data):
            ticket = data["tickets"][int(number) - 1]
            if session["role"] == "seller" and ticket.get("sellerId") != session["seller_id"]:
                raise RequestError(403, "Solo podés modificar los números asignados a tu cuenta.")
            status_changed = ticket["status"] != updates.get("status", ticket["status"])
            if (
                session["role"] == "seller"
                and updates.get("status") == "Pagado"
                and status_changed
            ):
                raise RequestError(403, "Solo administración puede confirmar una transferencia como Pagado.")
            if (
                updates.get("status") == "Asignado"
                and ticket["status"] != "Asignado"
            ):
                raise RequestError(400, "Asigná los números desde la herramienta de rangos.")
            if (
                ticket["status"] == "Asignado"
                and updates.get("sellerId", ticket.get("sellerId")) != ticket.get("sellerId")
            ):
                raise RequestError(400, "Devolvé primero el número a disponibles antes de cambiarlo de vendedor.")
            ticket.update(updates)
            if "sellerId" in updates:
                seller = next(
                    (item for item in data["sellers"] if item["id"] == updates["sellerId"] and item["active"]),
                    None,
                )
                existing_seller = next(
                    (item for item in data["sellers"] if item["id"] == updates["sellerId"]),
                    None,
                )
                if updates["sellerId"] and not seller and not (
                    session["role"] == "admin"
                    and ticket.get("sellerId") == updates["sellerId"]
                    and existing_seller
                ):
                    raise RequestError(400, "El vendedor seleccionado no está activo.")
                ticket["sellerName"] = seller["name"] if seller else (
                    existing_seller["name"] if existing_seller else ""
                )
                ticket["seller"] = ticket["sellerName"]
            if status_changed and ticket["status"] in ("Vendido", "Pagado") and not ticket["soldAt"]:
                ticket["soldAt"] = datetime.now().date().isoformat()
            if status_changed and ticket["status"] != "Disponible" and not ticket["createdAt"]:
                ticket["createdAt"] = now_iso()
            if ticket["status"] == "Asignado" and not ticket.get("allocationId"):
                raise RequestError(400, "Asigná los números desde la herramienta de rangos.")
            if ticket["status"] == "Disponible":
                allocation_id = ticket.get("allocationId", "")
                if allocation_id:
                    allocation = next(
                        (item for item in data["allocations"] if item["id"] == allocation_id),
                        None,
                    )
                    if allocation and number not in allocation["returnedNumbers"]:
                        allocation["returnedNumbers"].append(number)
                ticket.update(
                    {
                        "name": "",
                        "surname": "",
                        "phone": "",
                        "soldAt": "",
                        "proof": "",
                        "seller": "",
                        "notes": "",
                        "createdAt": "",
                        "sellerId": "",
                        "sellerName": "",
                        "allocationId": "",
                        "allocationRange": "",
                        "allocatedAt": "",
                    }
                )
            elif any(not isinstance(ticket.get(field), str) or not ticket[field].strip() for field in ("name", "surname", "phone")):
                raise RequestError(400, "Para registrar una reserva o venta, completá nombre, apellido y teléfono.")
            elif ticket["status"] == "Pagado" and not ticket["proof"].strip():
                raise RequestError(400, "Antes de marcar Pagado, cargá la referencia del comprobante verificado.")
            elif (
                status_changed
                and ticket["status"] != "Disponible"
                and not ticket.get("sellerId")
                and session["role"] == "admin"
            ):
                raise RequestError(400, "Asigná un vendedor a esta venta.")
            ticket["updatedAt"] = now_iso()
            return ticket

        ticket = store.update(apply)
        return self.send_json(200, {"ticket": ticket})

    @staticmethod
    def allocation_bounds(payload):
        seller_id = payload.get("sellerId")
        start = payload.get("start")
        end = payload.get("end")
        if (
            not isinstance(seller_id, str)
            or not seller_id
            or type(start) is not int
            or type(end) is not int
            or not 1 <= start <= end <= TICKET_COUNT
        ):
            raise RequestError(400, "Elegí un vendedor y un rango válido entre 001 y 500.")
        return seller_id, start, end

    def preview_allocation(self, payload):
        seller_id, start, end = self.allocation_bounds(payload)
        data = store.snapshot()
        seller = next(
            (item for item in data["sellers"] if item["id"] == seller_id and item["active"]),
            None,
        )
        if not seller:
            raise RequestError(400, "El vendedor seleccionado no está activo.")
        selected = [
            ticket for ticket in data["tickets"]
            if start <= int(ticket["number"]) <= end
        ]
        return self.send_json(
            200,
            {
                "seller": self.public_seller(seller),
                "start": f"{start:03d}",
                "end": f"{end:03d}",
                "numbers": [ticket["number"] for ticket in selected if ticket["status"] == "Disponible"],
                "unavailable": [
                    {"number": ticket["number"], "status": ticket["status"]}
                    for ticket in selected
                    if ticket["status"] != "Disponible"
                ],
            },
        )

    def create_allocation(self, payload):
        seller_id, start, end = self.allocation_bounds(payload)
        numbers = payload.get("numbers")
        if (
            not isinstance(numbers, list)
            or not numbers
            or any(
                not isinstance(number, str)
                or not re.fullmatch(r"\d{3}", number)
                or not start <= int(number) <= end
                for number in numbers
            )
            or len(numbers) != len(set(numbers))
        ):
            raise RequestError(400, "No hay números disponibles para asignar en ese rango.")
        sorted_numbers = sorted(numbers, key=int)

        def allocate(data):
            seller = next(
                (item for item in data["sellers"] if item["id"] == seller_id and item["active"]),
                None,
            )
            if not seller:
                raise RequestError(400, "El vendedor seleccionado ya no está activo.")
            by_number = {ticket["number"]: ticket for ticket in data["tickets"]}
            changed = [number for number in sorted_numbers if by_number[number]["status"] != "Disponible"]
            if changed:
                raise RequestError(
                    409,
                    "La disponibilidad cambió para "
                    + ", ".join(changed)
                    + ". Volvé a revisar el rango antes de asignarlo.",
                )
            timestamp = now_iso()
            allocation = {
                "id": secrets.token_urlsafe(12),
                "sellerId": seller["id"],
                "sellerName": seller["name"],
                "start": f"{start:03d}",
                "end": f"{end:03d}",
                "numbers": sorted_numbers,
                "returnedNumbers": [],
                "createdAt": timestamp,
            }
            data["allocations"].append(allocation)
            range_label = f"{start:03d}-{end:03d}"
            for number in sorted_numbers:
                ticket = by_number[number]
                ticket.update(
                    {
                        "status": "Asignado",
                        "sellerId": seller["id"],
                        "sellerName": seller["name"],
                        "seller": seller["name"],
                        "allocationId": allocation["id"],
                        "allocationRange": range_label,
                        "allocatedAt": timestamp,
                        "updatedAt": timestamp,
                    }
                )
            return allocation

        return self.send_json(201, {"allocation": store.update(allocate)})

    def preview_random_packet(self, payload):
        seller_id = payload.get("sellerId")
        if not isinstance(seller_id, str) or not seller_id:
            raise RequestError(400, "Elegí un vendedor para preparar el paquete.")
        data = store.snapshot()
        seller = next(
            (item for item in data["sellers"] if item["id"] == seller_id and item["active"]),
            None,
        )
        if not seller:
            raise RequestError(400, "El vendedor seleccionado no está activo.")
        counts = {status: 0 for status in STATUSES}
        for ticket in data["tickets"]:
            counts[ticket["status"]] += 1
        available = counts["Disponible"]
        return self.send_json(
            200,
            {
                "seller": self.public_seller(seller),
                "availableCount": available,
                "unavailableCount": TICKET_COUNT - available,
                "ready": available == TICKET_COUNT,
                "pageCount": 25,
                "numbersPerPage": 20,
                "statusCounts": counts,
            },
        )

    def create_random_packet(self, payload):
        seller_id = payload.get("sellerId")
        if not isinstance(seller_id, str) or not seller_id:
            raise RequestError(400, "Elegí un vendedor para asignarle el paquete.")

        def allocate(data):
            seller = next(
                (item for item in data["sellers"] if item["id"] == seller_id and item["active"]),
                None,
            )
            if not seller:
                raise RequestError(400, "El vendedor seleccionado ya no está activo.")
            available = [ticket for ticket in data["tickets"] if ticket["status"] == "Disponible"]
            if len(available) != TICKET_COUNT:
                raise RequestError(
                    409,
                    f"El paquete requiere los 500 números disponibles; ahora hay {len(available)}. "
                    "No se modificó ningún número.",
                )
            timestamp = now_iso()
            numbers = [ticket["number"] for ticket in available]
            print_order = numbers.copy()
            secrets.SystemRandom().shuffle(print_order)
            allocation = {
                "id": secrets.token_urlsafe(12),
                "sellerId": seller["id"],
                "sellerName": seller["name"],
                "start": "001",
                "end": "500",
                "numbers": sorted(numbers, key=int),
                "returnedNumbers": [],
                "type": "flyer-packet",
                "pageSize": 20,
                "printOrder": print_order,
                "createdAt": timestamp,
            }
            data["allocations"].append(allocation)
            for ticket in available:
                ticket.update(
                    {
                        "status": "Asignado",
                        "sellerId": seller["id"],
                        "sellerName": seller["name"],
                        "seller": seller["name"],
                        "allocationId": allocation["id"],
                        "allocationRange": "001-500 (25 planillas)",
                        "allocatedAt": timestamp,
                        "updatedAt": timestamp,
                    }
                )
            return allocation

        return self.send_json(201, {"allocation": store.update(allocate)})

    def list_allocations(self):
        data = store.snapshot()
        tickets_by_allocation = {}
        for ticket in data["tickets"]:
            allocation_id = ticket.get("allocationId", "")
            if allocation_id:
                tickets_by_allocation.setdefault(allocation_id, []).append(ticket)
        allocations = []
        for allocation in reversed(data["allocations"]):
            current = tickets_by_allocation.get(allocation["id"], [])
            active = [ticket["number"] for ticket in current if ticket["status"] == "Asignado"]
            allocations.append(
                {
                    **allocation,
                    "availableNumbers": sorted(active, key=int),
                    "soldCount": sum(ticket["status"] in ("Vendido", "Pagado") for ticket in current),
                    "pendingCount": sum(ticket["status"] == "Reservado" for ticket in current),
                    "isFlyerPacket": allocation.get("type") == "flyer-packet",
                    "printPageCount": (
                        (len(active) + allocation["pageSize"] - 1) // allocation["pageSize"]
                        if allocation.get("type") == "flyer-packet"
                        else 1
                    ),
                }
            )
        return self.send_json(200, {"allocations": allocations})

    def print_allocation(self, allocation_id):
        data = store.snapshot()
        allocation = next((item for item in data["allocations"] if item["id"] == allocation_id), None)
        if not allocation:
            raise RequestError(404, "No se encontró ese rango asignado.")
        active_numbers = [
            ticket["number"]
            for ticket in data["tickets"]
            if ticket.get("allocationId") == allocation_id and ticket["status"] == "Asignado"
        ]
        if allocation.get("type") == "flyer-packet":
            active_set = set(active_numbers)
            ordered = [number for number in allocation["printOrder"] if number in active_set]
            page_size = allocation["pageSize"]
            pages = [
                ordered[offset:offset + page_size]
                for offset in range(0, len(ordered), page_size)
            ]
            return self.send_json(
                200,
                {
                    "allocation": {
                        "id": allocation["id"],
                        "sellerName": allocation["sellerName"],
                        "start": allocation["start"],
                        "end": allocation["end"],
                        "createdAt": allocation["createdAt"],
                        "type": allocation["type"],
                        "pageSize": page_size,
                    },
                    "pages": pages,
                    "numbers": ordered,
                },
            )
        return self.send_json(
            200,
            {
                "allocation": {
                    "id": allocation["id"],
                    "sellerName": allocation["sellerName"],
                    "start": allocation["start"],
                    "end": allocation["end"],
                    "createdAt": allocation["createdAt"],
                },
                "numbers": sorted(active_numbers, key=int),
            },
        )

    def release_allocation(self, allocation_id):
        def release(data):
            allocation = next((item for item in data["allocations"] if item["id"] == allocation_id), None)
            if not allocation:
                raise RequestError(404, "No se encontró ese rango asignado.")
            released = []
            for ticket in data["tickets"]:
                if ticket.get("allocationId") != allocation_id or ticket["status"] != "Asignado":
                    continue
                released.append(ticket["number"])
                ticket.update(
                    {
                        "status": "Disponible",
                        "sellerId": "",
                        "sellerName": "",
                        "seller": "",
                        "allocationId": "",
                        "allocationRange": "",
                        "allocatedAt": "",
                        "updatedAt": now_iso(),
                    }
                )
            allocation["returnedNumbers"] = sorted(
                set(allocation["returnedNumbers"] + released),
                key=int,
            )
            allocation["closedAt"] = now_iso()
            return {"allocationId": allocation_id, "releasedNumbers": sorted(released, key=int)}

        return self.send_json(200, store.update(release))

    @staticmethod
    def validate_seller_phone(value):
        if not isinstance(value, str):
            raise RequestError(400, "Ingresá el WhatsApp del vendedor con característica y código de país.")
        phone = re.sub(r"\D", "", value)
        if not 8 <= len(phone) <= 15:
            raise RequestError(400, "Ingresá el WhatsApp del vendedor con característica y código de país.")
        return phone

    def create_seller(self, payload):
        name = self.clean_text(payload.get("name"), "Nombre del vendedor", 100)
        phone = self.validate_seller_phone(payload.get("phone"))
        password = payload.get("password")
        if not isinstance(password, str) or len(password) < 12:
            raise RequestError(400, "La contraseña del vendedor debe tener al menos 12 caracteres.")
        phone_digits = re.sub(r"\D", "", phone)
        seller = {
            "id": secrets.token_urlsafe(12),
            "name": name,
            "phone": phone,
            "passwordHash": hash_seller_password(password),
            "active": True,
            "createdAt": now_iso(),
        }

        def create(data):
            if any(re.sub(r"\D", "", item["phone"]) == phone_digits for item in data["sellers"]):
                raise RequestError(409, "Ya existe un vendedor con ese teléfono.")
            data["sellers"].append(seller)
            return self.public_seller(seller)

        return self.send_json(201, {"seller": store.update(create)})

    def update_seller(self, seller_id, payload):
        allowed = {"name", "phone", "active", "password"}
        if not payload or any(key not in allowed for key in payload):
            raise RequestError(400, "Los datos del vendedor no son válidos.")
        updates = {}
        if "name" in payload:
            updates["name"] = self.clean_text(payload["name"], "Nombre del vendedor", 100)
        if "phone" in payload:
            updates["phone"] = self.validate_seller_phone(payload["phone"])
        if "active" in payload:
            if not isinstance(payload["active"], bool):
                raise RequestError(400, "El estado del vendedor no es válido.")
            updates["active"] = payload["active"]
        if "password" in payload:
            password = payload["password"]
            if not isinstance(password, str) or len(password) < 12:
                raise RequestError(400, "La contraseña del vendedor debe tener al menos 12 caracteres.")
            updates["passwordHash"] = hash_seller_password(password)

        def update(data):
            seller = next((item for item in data["sellers"] if item["id"] == seller_id), None)
            if not seller:
                raise RequestError(404, "No se encontró ese vendedor.")
            if "phone" in updates:
                phone_digits = re.sub(r"\D", "", updates["phone"])
                if any(
                    item["id"] != seller_id and re.sub(r"\D", "", item["phone"]) == phone_digits
                    for item in data["sellers"]
                ):
                    raise RequestError(409, "Ya existe un vendedor con ese teléfono.")
            seller.update(updates)
            for ticket in data["tickets"]:
                if ticket.get("sellerId") == seller_id and "name" in updates:
                    ticket["sellerName"] = updates["name"]
                    ticket["seller"] = updates["name"]
            for allocation in data["allocations"]:
                if allocation.get("sellerId") == seller_id and "name" in updates:
                    allocation["sellerName"] = updates["name"]
            return self.public_seller(seller)

        return self.send_json(200, {"seller": store.update(update)})

    def acknowledge_conflict(self, conflict_id):
        if self.read_json() != {"acknowledged": True}:
            raise RequestError(400, "La confirmación del aviso no es válida.")
        conflict = store.acknowledge_conflict(conflict_id)
        return self.send_json(200, {"conflict": conflict})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    print(f"Servidor de la rifa escuchando en el puerto {port}.", flush=True)
    server.serve_forever()
