import socket
import threading
import time 
from protocol import PORT, DISCONNECT_MESSAGE, send_msg, recv_msg
from dotenv import load_dotenv
import os

load_dotenv()

HEADER = 64
SERVER = os.getenv('SERVER')
ADDR = (SERVER, PORT)
FORMAT = "utf-8"
MAX_NICK = 20

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(ADDR)

clients = {}  
clients_lock = threading.Lock()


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


def show_active_users(conn):
    for c in clients:
        send_msg(conn, f"user[]: {c.values()}")

def handle_client(conn, addr):
    print(f"[NEW CONNECTION] {addr} connected.")

    try:
        username = recv_msg(conn)
        if username is None:
            conn.close()
            return

        with clients_lock:
            while username in clients.values():
                username += "_"
            clients[conn] = username
            send_msg(conn, f"[SERVER] Hello {username}! Users online: {len(clients)}")
        
        print(f"[JOIN] {username} ({addr})")
        broadcast(f"[SERVER] {username} has connected!", sender=conn)

        while True:
            msg = recv_msg(conn)
            if msg is None or msg.lower() == DISCONNECT_MESSAGE:
                break

            if msg.startswith("/"):
                parts = msg.split(maxsplit=1)
                command = parts[0]
                arg = parts[1] if len(parts) > 1 else ""

                if command == "/nick":
                    username = change_nick(conn, username, arg)
                elif command == "/users":
                    with clients_lock:
                        names = sorted(clients.values(), key=str.lower)
                        send_msg(conn, f"[SERVER] Online ({len(names)}): {', '.join(names)}")
                elif command == "/help":
                    with clients_lock:
                        send_msg(conn, "[SERVER] COMMANDS: /nick <new>, /users, /help, /quit")
                else:
                    with clients_lock:
                        send_msg(conn, f"[SERVER] Unknown command: {command}")
                continue

            print(f"[{username}]: {msg}")
            broadcast(f"[{username}]: {msg}")
    except OSError:
        pass
    finally:
        with clients_lock:
            was_logged = clients.pop(conn, None)
        conn.close()
        if was_logged:
            print(f"[LEAVE] {was_logged} ({addr})")
            broadcast(f"[SERVER] {was_logged} left...")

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
