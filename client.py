import os
import socket
import threading
from datetime import datetime

from dotenv import load_dotenv

from protocol import PORT, recv_msg, send_msg

load_dotenv()
os.system("")

SERVER = os.getenv("SERVER")
ADDR = (SERVER, PORT)

GRAY = "\033[90m"
YELLOW = "\033[33m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
RESET = "\033[0m"


def clock(ts):
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def format_msg(msg):
    kind = msg.get("type")
    t = GRAY + clock(msg.get("time", 0)) + RESET
    sender = msg.get("from", "?")
    text = msg.get("text", "")

    if kind == "chat":
        return f"{t} [{sender}]: {text}"
    if kind == "action":
        return f"{t} {CYAN}* {sender} {text}{RESET}"
    if kind == "private":
        return f"{t} {MAGENTA}[PM {sender} -> {msg.get('to', '?')}]: {text}{RESET}"
    if kind == "server":
        return f"{t} {YELLOW}[SERVER] {text}{RESET}"
    if kind == "users":
        users = msg.get("users", [])
        return f"{YELLOW}[SERVER] Online ({len(users)}): {', '.join(users)} | Admin: {msg.get('admin') or '-'}{RESET}"
    if kind == "history":
        lines = [format_msg(m) for m in msg.get("messages", [])]
        return "\n".join([f"{GRAY}--- last {len(lines)} messages ---{RESET}", *lines, f"{GRAY}---{RESET}"])
    return f"{GRAY}[?] {msg}{RESET}"


def parse_input(line):
    if line.startswith("/"):
        parts = line[1:].split(maxsplit=1)
        name = parts[0].lower() if parts else ""
        arg = parts[1] if len(parts) > 1 else ""
        if name == "quit":
            return {"type": "quit"}
        return {"type": "command", "name": name, "arg": arg}
    return {"type": "chat", "text": line}


client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(ADDR)


def receive_loop():
    while True:
        try:
            msg = recv_msg(client)
        except OSError:
            break
        if msg is None:
            print("[DISCONNECTED FROM THE SERVER] Press Enter to exit.")
            break
        print(format_msg(msg))


username = input("Podaj nick: ")
send_msg(client, {"type": "hello", "nick": username})

receiver = threading.Thread(target=receive_loop, daemon=True)
receiver.start()

print("Write messages, /quit to leave.\n")
while True:
    try:
        line = input()
    except (EOFError, KeyboardInterrupt):
        line = "/quit"
    print("\033[F\033[K", end="")

    if not receiver.is_alive():
        break
    if not line:
        continue

    msg = parse_input(line)
    try:
        send_msg(client, msg)
    except OSError:
        print("[CONNECTION LOST]")
        break
    if msg["type"] == "quit":
        break

client.close()
