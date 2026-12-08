import asyncio
import json
import os

from dotenv import load_dotenv

load_dotenv()

HEADER = 64
MAX_MSG = 64 * 1024
PORT = int(os.getenv("PORT"))
FORMAT = "utf-8"


def encode_msg(obj):
    message = json.dumps(obj, ensure_ascii=False).encode(FORMAT)
    header = str(len(message)).encode(FORMAT)
    header += b" " * (HEADER - len(header))
    return header + message


def parse_header(header):
    try:
        length = int(header.decode(FORMAT))
    except (UnicodeDecodeError, ValueError):
        return None
    if not 0 < length <= MAX_MSG:
        return None
    return length


def decode_msg(data):
    try:
        obj = json.loads(data.decode(FORMAT))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    return obj


def recv_exact(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def send_msg(conn, obj):
    conn.sendall(encode_msg(obj))


def recv_msg(conn):
    header = recv_exact(conn, HEADER)
    if header is None:
        return None
    length = parse_header(header)
    if length is None:
        return None
    message = recv_exact(conn, length)
    if message is None:
        return None
    return decode_msg(message)


async def recv_msg_async(reader):
    try:
        length = parse_header(await reader.readexactly(HEADER))
        if length is None:
            return None
        return decode_msg(await reader.readexactly(length))
    except asyncio.IncompleteReadError:
        return None
