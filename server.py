import logging
import os
import socket
import threading
import time
from collections import deque

from dotenv import load_dotenv

from protocol import PORT, recv_msg, send_msg

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("server")

SERVER = os.getenv("SERVER")
ADDR = (SERVER, PORT)
MAX_NICK = 20
HISTORY_SIZE = 20

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(ADDR)

clients = {}
clients_lock = threading.Lock()
admin_conn = None
history = deque(maxlen=HISTORY_SIZE)


def server_msg(text):
    return {"type": "server", "text": text, "time": time.time()}


def public_msg(kind, nick, text):
    return {"type": kind, "from": nick, "text": text, "time": time.time()}


def send_to(conn, obj):
    with clients_lock:
        send_msg(conn, obj)


def broadcast(obj, sender=None, store=False):
    with clients_lock:
        if store:
            history.append(obj)
        dead = []
        for conn in clients:
            if conn is sender:
                continue
            try:
                send_msg(conn, obj)
            except OSError:
                dead.append(conn)
        for conn in dead:
            clients.pop(conn, None)


def clean_nick(nick):
    nick = nick.strip().replace(" ", "_")[:MAX_NICK]
    return nick or "guest"


def find_conn(nick):
    for conn, name in clients.items():
        if name == nick:
            return conn
    return None


def change_nick(conn, old, arg):
    new = arg.strip()

    if not new:
        send_to(conn, server_msg("Use: /nick <new_nick>"))
        return old
    if " " in new or len(new) > MAX_NICK:
        send_to(conn, server_msg(f"Nick without space, max {MAX_NICK} characters."))
        return old

    with clients_lock:
        if new in clients.values():
            send_msg(conn, server_msg(f"Nick {new} is already taken."))
            return old
        clients[conn] = new

    log.info("[NICK] %s -> %s", old, new)
    broadcast(server_msg(f"{old} changed nick to {new}."))
    return new


def private_msg(conn, sender, arg):
    parts = arg.split(maxsplit=1)
    if len(parts) < 2:
        send_to(conn, server_msg("Use: /msg <nick> <text>"))
        return

    nick, text = parts
    with clients_lock:
        target = find_conn(nick)
        if target is None:
            send_msg(conn, server_msg(f"There is no user {nick}."))
            return
        msg = {"type": "private", "from": sender, "to": nick, "text": text, "time": time.time()}
        if target is not conn:
            try:
                send_msg(target, msg)
            except OSError:
                pass
        send_msg(conn, msg)

    log.info("[PM] %s -> %s", sender, nick)


def kick_user(conn, nick):
    nick = nick.strip()
    with clients_lock:
        if conn is not admin_conn:
            send_msg(conn, server_msg("Only admin can kick."))
            return
        if not nick:
            send_msg(conn, server_msg("Use: /kick <nick>"))
            return
        target = find_conn(nick)
        if target is None:
            send_msg(conn, server_msg(f"There is no user {nick}."))
            return
        if target is conn:
            send_msg(conn, server_msg("You can't kick yourself."))
            return

        admin = clients[conn]
        clients.pop(target, None)
        try:
            send_msg(target, server_msg("You were kicked by admin."))
            target.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    log.info("[KICK] %s by %s", nick, admin)
    broadcast(server_msg(f"{nick} was kicked."))


def send_users(conn):
    with clients_lock:
        names = sorted(clients.values(), key=str.lower)
        send_msg(conn, {"type": "users", "users": names, "admin": clients.get(admin_conn)})


def handle_command(conn, username, name, arg):
    if name == "nick":
        return change_nick(conn, username, arg)

    if name == "users":
        send_users(conn)
    elif name == "msg":
        private_msg(conn, username, arg)
    elif name == "me":
        if arg.strip():
            log.info("* %s %s", username, arg)
            broadcast(public_msg("action", username, arg), store=True)
        else:
            send_to(conn, server_msg("Use: /me <action>"))
    elif name == "dance":
        broadcast(public_msg("action", username, "dances"), store=True)
    elif name == "kick":
        kick_user(conn, arg)
    elif name == "help":
        send_to(conn, server_msg(
            "COMMANDS: /nick <new>, /users, /msg <nick> <text>, /me <action>, "
            "/dance, /kick <nick> (admin), /help, /quit"
        ))
    else:
        send_to(conn, server_msg(f"Unknown command: /{name}"))
    return username


def handle_client(conn, addr):
    global admin_conn
    log.info("[NEW CONNECTION] %s:%s", *addr)
    try:
        hello = recv_msg(conn)
        if hello is None or hello.get("type") != "hello" or not isinstance(hello.get("nick"), str):
            log.warning("Bad handshake from %s:%s", *addr)
            return
        username = clean_nick(hello["nick"])

        with clients_lock:
            while username in clients.values():
                username += "_"
            clients[conn] = username
            if admin_conn is None:
                admin_conn = conn
            send_msg(conn, server_msg(f"Hello {username}! Users online: {len(clients)}. Type /help"))
            if admin_conn is conn:
                send_msg(conn, server_msg("You are the admin."))
            if history:
                send_msg(conn, {"type": "history", "messages": list(history)})

        log.info("[JOIN] %s", username)
        broadcast(server_msg(f"{username} has connected!"), sender=conn)

        while True:
            msg = recv_msg(conn)
            if msg is None or msg.get("type") == "quit":
                break

            kind = msg.get("type")
            if kind == "chat":
                text = msg.get("text")
                if isinstance(text, str) and text.strip():
                    log.info("[%s]: %s", username, text)
                    broadcast(public_msg("chat", username, text), store=True)
            elif kind == "command":
                name, arg = msg.get("name"), msg.get("arg", "")
                if isinstance(name, str) and isinstance(arg, str):
                    username = handle_command(conn, username, name.lower(), arg)
            else:
                send_to(conn, server_msg(f"Unknown message type: {kind}"))
    except OSError:
        pass
    except Exception:
        log.exception("Unexpected error for %s:%s", *addr)
    finally:
        new_admin = None
        with clients_lock:
            was_logged = clients.pop(conn, None)
            if conn is admin_conn:
                admin_conn = next(iter(clients), None)
                new_admin = clients.get(admin_conn)
        conn.close()
        if was_logged:
            log.info("[LEAVE] %s", was_logged)
            broadcast(server_msg(f"{was_logged} left..."))
        if new_admin:
            log.info("[ADMIN] %s", new_admin)
            broadcast(server_msg(f"{new_admin} is the new admin."))


def start():
    server.listen()
    log.info("[LISTENING] Server is listening on %s:%s", SERVER, PORT)
    while True:
        conn, addr = server.accept()
        thread = threading.Thread(
            target=handle_client, args=(conn, addr), name=f"{addr[0]}:{addr[1]}", daemon=True
        )
        thread.start()
        log.info("[ACTIVE CONNECTIONS] %s", threading.active_count() - 1)


log.info("[STARTING] server is starting...")
start()
