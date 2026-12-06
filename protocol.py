import json
import os

from dotenv import load_dotenv

load_dotenv()

HEADER = 64
MAX_MSG = 64 * 1024
PORT = int(os.getenv("PORT"))
FORMAT = "utf-8"


def recv_exact(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def send_msg(conn, obj):
    message = json.dumps(obj, ensure_ascii=False).encode(FORMAT)
    header = str(len(message)).encode(FORMAT)
    header += b" " * (HEADER - len(header))
    conn.sendall(header + message)


def recv_msg(conn):
    header = recv_exact(conn, HEADER)
    if header is None:
        return None
    try:
        length = int(header.decode(FORMAT))
    except (UnicodeDecodeError, ValueError):
        return None
    if not 0 < length <= MAX_MSG:
        return None

    message = recv_exact(conn, length)
    if message is None:
        return None
    try:
        obj = json.loads(message.decode(FORMAT))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    return obj
