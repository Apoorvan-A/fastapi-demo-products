import socket
import threading
import hashlib
import base64
import struct
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(threadName)s] %(message)s")
logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
PORT = 8765

WS_MAGIC = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONTINUATION = 0x0
OP_TEXT         = 0x1
OP_BINARY       = 0x2
OP_CLOSE        = 0x8
OP_PING         = 0x9
OP_PONG         = 0xA


def _parse_http_request(data: bytes) -> dict[str, str]:
    lines = data.decode("utf-8", errors="replace").split("\r\n")
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ": " in line:
            name, _, value = line.partition(": ")
            headers[name.lower()] = value.strip()
    return headers


def _compute_accept_key(client_key: str) -> str:
    combined = client_key + WS_MAGIC
    digest = hashlib.sha1(combined.encode("utf-8")).digest()
    return base64.b64encode(digest).decode("utf-8")


def perform_handshake(conn: socket.socket) -> bool:
    raw = b""
    while b"\r\n\r\n" not in raw:
        chunk = conn.recv(4096)
        if not chunk:
            return False
        raw += chunk

    headers = _parse_http_request(raw)

    if headers.get("upgrade", "").lower() != "websocket":
        conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        return False

    client_key = headers.get("sec-websocket-key", "")
    if not client_key:
        conn.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        return False

    accept_key = _compute_accept_key(client_key)

    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept_key}\r\n"
        "\r\n"
    )
    conn.sendall(response.encode("utf-8"))
    return True


def encode_frame(payload: bytes, opcode: int = OP_TEXT) -> bytes:
    length = len(payload)
    header = bytes([0x80 | opcode])

    if length <= 125:
        header += bytes([length])
    elif length <= 65535:
        header += struct.pack("!BH", 126, length)
    else:
        header += struct.pack("!BQ", 127, length)

    return header + payload


def decode_frame(conn: socket.socket) -> tuple[int, bytes] | None:
    def recv_exact(n: int) -> bytes | None:
        buf = b""
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                return None
            buf += chunk
        return buf

    header = recv_exact(2)
    if not header:
        return None

    opcode = header[0] & 0x0F
    masked = (header[1] & 0x80) != 0
    length = header[1] & 0x7F

    if length == 126:
        ext = recv_exact(2)
        if not ext:
            return None
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = recv_exact(8)
        if not ext:
            return None
        length = struct.unpack("!Q", ext)[0]

    mask_key = b""
    if masked:
        mask_key = recv_exact(4)
        if not mask_key:
            return None

    payload = recv_exact(length)
    if payload is None:
        return None

    if masked:
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))

    return opcode, payload


clients: list[socket.socket] = []
clients_lock = threading.Lock()


def broadcast(message: bytes, sender: socket.socket) -> None:
    frame = encode_frame(message, OP_TEXT)
    with clients_lock:
        for client in list(clients):
            if client is not sender:
                try:
                    client.sendall(frame)
                except OSError:
                    clients.remove(client)


def handle_client(conn: socket.socket, addr: tuple) -> None:
    logger.info("New connection from %s:%s", *addr)

    if not perform_handshake(conn):
        logger.warning("Handshake failed for %s:%s", *addr)
        conn.close()
        return

    logger.info("Handshake complete for %s:%s", *addr)

    with clients_lock:
        clients.append(conn)

    try:
        while True:
            result = decode_frame(conn)
            if result is None:
                break

            opcode, payload = result

            if opcode == OP_TEXT:
                text = payload.decode("utf-8", errors="replace")
                logger.info("Message from %s:%s → %s", *addr, text)
                conn.sendall(encode_frame(payload, OP_TEXT))
                broadcast(payload, conn)

            elif opcode == OP_BINARY:
                logger.info("Binary frame (%d bytes) from %s:%s", len(payload), *addr)
                conn.sendall(encode_frame(payload, OP_BINARY))

            elif opcode == OP_PING:
                conn.sendall(encode_frame(payload, OP_PONG))

            elif opcode == OP_CLOSE:
                conn.sendall(encode_frame(payload, OP_CLOSE))
                break

    except OSError as e:
        logger.warning("Socket error for %s:%s — %s", *addr, e)
    finally:
        with clients_lock:
            if conn in clients:
                clients.remove(conn)
        conn.close()
        logger.info("Connection closed for %s:%s", *addr)


def run_server() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(5)
    logger.info("WebSocket server listening on ws://%s:%s", HOST, PORT)

    try:
        while True:
            conn, addr = server.accept()
            thread = threading.Thread(
                target=handle_client,
                args=(conn, addr),
                daemon=True,
                name=f"client-{addr[0]}:{addr[1]}",
            )
            thread.start()
    except KeyboardInterrupt:
        logger.info("Shutting down.")
    finally:
        server.close()


if __name__ == "__main__":
    run_server()
