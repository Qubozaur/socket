import socket
import threading
from protocol import PORT, DISCONNECT_MESSAGE, send_msg, recv_msg
from dotenv import load_dotenv
import os

load_dotenv()

SERVER = os.getenv('SERVER')
ADDR = (SERVER, PORT)
MAX_NICK = 20

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(ADDR)

clients = {}
clients_lock = threading.Lock()
admin_conn = None  # admin trzymany po polaczeniu, nie po nicku


def broadcast(text, sender=None):
    with clients_lock:
        dead = []
        for conn in clients:
            if conn is sender:
                continue
            try:
                send_msg(conn, text)
            except OSError:
                dead.append(conn)
        for conn in dead:
            clients.pop(conn, None)


def clean_nick(nick):
    nick = nick.strip().replace(" ", "_")[:MAX_NICK]
    return nick or "guest"


def change_nick(conn, old, arg):
    new = arg.strip()

    if not new:
        with clients_lock:
            send_msg(conn, "[SERVER] Use: /nick new_nick")
        return old
    if " " in new or len(new) > MAX_NICK:
        with clients_lock:
            send_msg(conn, f"[SERVER] Nick without space, max {MAX_NICK} characters.")
        return old

    with clients_lock:
        if new in clients.values():
            send_msg(conn, f"[SERVER] Nick {new} is already taken.")
            return old
        clients[conn] = new

    print(f"[NICK] {old} changed nick to {new}")
    broadcast(f"[SERVER] {old} changed nick to {new}.")
    return new


def find_conn(nick):
    # wywolywac tylko z zalozonym clients_lock
    for conn, name in clients.items():
        if name == nick:
            return conn
    return None


def kick_user(conn, nick):
    nick = nick.strip()
    with clients_lock:
        if conn is not admin_conn:
            send_msg(conn, "[SERVER] Only admin can kick.")
            return
        if not nick:
            send_msg(conn, "[SERVER] Use: /kick <nick>")
            return
        target = find_conn(nick)
        if target is None:
            send_msg(conn, f"[SERVER] There is no user {nick}.")
            return
        if target is conn:
            send_msg(conn, "[SERVER] You can't kick yourself.")
            return

        # usuwamy ze slownika, wiec finally w watku wyrzuconego nie wypisze "left"
        clients.pop(target, None)
        try:
            send_msg(target, "[SERVER] You were kicked by admin.")
            # shutdown konczy recv w watku wyrzuconego, on sam zamknie gniazdo
            target.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    print(f"[KICK] {nick}")
    broadcast(f"[SERVER] {nick} was kicked.")


def handle_client(conn, addr):
    global admin_conn
    print(f"[NEW CONNECTION] {addr} connected.")
    try:
        username = recv_msg(conn)
        if username is None:
            conn.close()
            return
        username = clean_nick(username)

        with clients_lock:
            while username in clients.values():
                username += "_"
            clients[conn] = username
            if admin_conn is None:
                admin_conn = conn
            send_msg(conn, f"[SERVER] Hello {username}! Users online: {len(clients)}. Type /help")
            if admin_conn is conn:
                send_msg(conn, "[SERVER] You are the admin.")

        print(f"[JOIN] {username} ({addr})")
        broadcast(f"[SERVER] {username} has connected!", sender=conn)

        while True:
            msg = recv_msg(conn)
            if msg is None or msg == DISCONNECT_MESSAGE:
                break

            if msg.startswith("/"):
                parts = msg.split(maxsplit=1)
                command = parts[0].lower()
                arg = parts[1] if len(parts) > 1 else ""

                if command == "/nick":
                    username = change_nick(conn, username, arg)
                elif command == "/users":
                    with clients_lock:
                        names = sorted(clients.values(), key=str.lower)
                        send_msg(conn, f"[SERVER] Online ({len(names)}): {', '.join(names)}")
                        send_msg(conn, f"[SERVER] Admin: {clients.get(admin_conn, '-')}")
                elif command == "/kick":
                    kick_user(conn, arg)
                elif command == "/help":
                    with clients_lock:
                        send_msg(conn, "[SERVER] COMMANDS: /nick <new>, /users, /dance, /kick <nick> (admin), /help, /quit")
                elif command == "/dance":
                    broadcast(f"[DANCE] {username} dances")
                else:
                    with clients_lock:
                        send_msg(conn, f"[SERVER] Unknown command: {command}")
                continue

            print(f"[{username}]: {msg}")
            broadcast(f"[{username}]: {msg}")
    except OSError:
        pass
    finally:
        new_admin = None
        with clients_lock:
            was_logged = clients.pop(conn, None)
            # admin wyszedl lub zostal rozlaczony: admin przechodzi na nastepna osobe
            if conn is admin_conn:
                admin_conn = next(iter(clients), None)
                new_admin = clients.get(admin_conn)
        conn.close()
        if was_logged:
            print(f"[LEAVE] {was_logged} ({addr})")
            broadcast(f"[SERVER] {was_logged} left...")
        if new_admin:
            print(f"[ADMIN] {new_admin}")
            broadcast(f"[SERVER] {new_admin} is the new admin.")


def start():
    server.listen()
    print(f"[LISTENING] Server is listening on {SERVER}")
    while True:
        conn, addr = server.accept()
        thread = threading.Thread(target=handle_client, args=(conn, addr), daemon=True)
        thread.start()
        print(f"[ACTIVE CONNECTIONS] {threading.active_count() - 1}")


print("[STARTING] server is starting...")
start()
