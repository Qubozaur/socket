import os 
from dotenv import load_dotenv

load_dotenv()

HEADER = 64
PORT = int(os.getenv("PORT"))
FORMAT = "utf-8"
DISCONNECT_MESSAGE = "[DISCONNECT]"


def recv_exact(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def send_msg(conn, text):
    message = text.encode(FORMAT)
    header = str(len(message)).encode(FORMAT)
    header += b" " * (HEADER - len(header))
    conn.sendall(header + message)


def recv_msg(conn):
    header = recv_exact(conn, HEADER)
    if header is None:
        return None
    message = recv_exact(conn, int(header.decode(FORMAT)))
    if message is None:
        return None
    return message.decode(FORMAT)

