import asyncio
import logging
import os
import time
from collections import deque
from dataclasses import dataclass, field

from dotenv import load_dotenv

from protocol import PORT, encode_msg, recv_msg_async

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("server_async")

SERVER = os.getenv("SERVER")
MAX_NICK = 20
HISTORY_SIZE = 20
QUEUE_SIZE = 100
HELLO_TIMEOUT = 10
CLOSE = object()


@dataclass(eq=False)
class Client:
    nick: str
    addr: str
    writer: asyncio.StreamWriter
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=QUEUE_SIZE))
    dropped: bool = False

    def send(self, obj):
        if self.dropped:
            return
        try:
            self.queue.put_nowait(obj)
        except asyncio.QueueFull:
            log.warning("[SLOW] %s does not read, dropping the connection", self.nick)
            self.dropped = True
            self.writer.transport.abort()


clients = []
admin = None
history = deque(maxlen=HISTORY_SIZE)


def server_msg(text):
    return {"type": "server", "text": text, "time": time.time()}


def public_msg(kind, nick, text):
    return {"type": kind, "from": nick, "text": text, "time": time.time()}


def broadcast(obj, sender=None, store=False):
    if store:
        history.append(obj)
    for client in clients:
        if client is not sender:
            client.send(obj)


def clean_nick(nick):
    nick = nick.strip().replace(" ", "_")[:MAX_NICK]
    return nick or "guest"


def find_client(nick):
    for client in clients:
        if client.nick == nick:
            return client
    return None


async def write_loop(client):
    try:
        while True:
            obj = await client.queue.get()
            if obj is CLOSE:
                client.writer.close()
                return
            client.writer.write(encode_msg(obj))
            await client.writer.drain()
    except OSError:
        pass


def change_nick(client, arg):
    new = arg.strip()
    if not new:
        client.send(server_msg("Use: /nick <new_nick>"))
        return
    if " " in new or len(new) > MAX_NICK:
        client.send(server_msg(f"Nick without space, max {MAX_NICK} characters."))
        return
    if find_client(new):
        client.send(server_msg(f"Nick {new} is already taken."))
        return

    old, client.nick = client.nick, new
    log.info("[NICK] %s -> %s", old, new)
    broadcast(server_msg(f"{old} changed nick to {new}."))


def private_msg(client, arg):
    parts = arg.split(maxsplit=1)
    if len(parts) < 2:
        client.send(server_msg("Use: /msg <nick> <text>"))
        return

    nick, text = parts
    target = find_client(nick)
    if target is None:
        client.send(server_msg(f"There is no user {nick}."))
        return

    msg = {"type": "private", "from": client.nick, "to": nick, "text": text, "time": time.time()}
    if target is not client:
        target.send(msg)
    client.send(msg)
    log.info("[PM] %s -> %s", client.nick, nick)


def kick_user(client, nick):
    nick = nick.strip()
    if client is not admin:
        client.send(server_msg("Only admin can kick."))
        return
    if not nick:
        client.send(server_msg("Use: /kick <nick>"))
        return
    target = find_client(nick)
    if target is None:
        client.send(server_msg(f"There is no user {nick}."))
        return
    if target is client:
        client.send(server_msg("You can't kick yourself."))
        return

    clients.remove(target)
    target.send(server_msg("You were kicked by admin."))
    target.send(CLOSE)
    log.info("[KICK] %s by %s", nick, client.nick)
    broadcast(server_msg(f"{nick} was kicked."))


def send_users(client):
    names = sorted((c.nick for c in clients), key=str.lower)
    client.send({"type": "users", "users": names, "admin": admin.nick if admin else None})


def handle_command(client, name, arg):
    if name == "nick":
        change_nick(client, arg)
    elif name == "users":
        send_users(client)
    elif name == "msg":
        private_msg(client, arg)
    elif name == "me":
        if arg.strip():
            log.info("* %s %s", client.nick, arg)
            broadcast(public_msg("action", client.nick, arg), store=True)
        else:
            client.send(server_msg("Use: /me <action>"))
    elif name == "dance":
        broadcast(public_msg("action", client.nick, "dances"), store=True)
    elif name == "kick":
        kick_user(client, arg)
    elif name == "help":
        client.send(server_msg(
            "COMMANDS: /nick <new>, /users, /msg <nick> <text>, /me <action>, "
            "/dance, /kick <nick> (admin), /help, /quit"
        ))
    else:
        client.send(server_msg(f"Unknown command: /{name}"))


def handle_message(client, msg):
    kind = msg.get("type")
    if kind == "chat":
        text = msg.get("text")
        if isinstance(text, str) and text.strip():
            log.info("[%s]: %s", client.nick, text)
            broadcast(public_msg("chat", client.nick, text), store=True)
    elif kind == "command":
        name, arg = msg.get("name"), msg.get("arg", "")
        if isinstance(name, str) and isinstance(arg, str):
            handle_command(client, name.lower(), arg)
    else:
        client.send(server_msg(f"Unknown message type: {kind}"))


async def handle_client(reader, writer):
    global admin
    host, port = writer.get_extra_info("peername")[:2]
    addr = f"{host}:{port}"
    log.info("[NEW CONNECTION] %s", addr)
    client = None
    writer_task = None

    try:
        hello = await asyncio.wait_for(recv_msg_async(reader), HELLO_TIMEOUT)
        if hello is None or hello.get("type") != "hello" or not isinstance(hello.get("nick"), str):
            log.warning("Bad handshake from %s", addr)
            return

        nick = clean_nick(hello["nick"])
        while find_client(nick):
            nick += "_"

        client = Client(nick, addr, writer)
        writer_task = asyncio.create_task(write_loop(client))
        clients.append(client)
        if admin is None:
            admin = client

        client.send(server_msg(f"Hello {nick}! Users online: {len(clients)}. Type /help"))
        if admin is client:
            client.send(server_msg("You are the admin."))
        if history:
            client.send({"type": "history", "messages": list(history)})

        log.info("[JOIN] %s (%s)", nick, addr)
        broadcast(server_msg(f"{nick} has connected!"), sender=client)

        while True:
            msg = await recv_msg_async(reader)
            if msg is None or msg.get("type") == "quit" or client not in clients:
                break
            handle_message(client, msg)
            await asyncio.sleep(0)
    except asyncio.TimeoutError:
        log.warning("No handshake from %s in %ss", addr, HELLO_TIMEOUT)
    except OSError:
        pass
    except Exception:
        log.exception("Unexpected error for %s", addr)
    finally:
        if client in clients:
            clients.remove(client)
            log.info("[LEAVE] %s", client.nick)
            broadcast(server_msg(f"{client.nick} left..."))
            if client is admin:
                admin = clients[0] if clients else None
                if admin:
                    log.info("[ADMIN] %s", admin.nick)
                    broadcast(server_msg(f"{admin.nick} is the new admin."))
        if writer_task:
            writer_task.cancel()
        writer.close()
        log.info("[ACTIVE CONNECTIONS] %s", len(clients))


async def main():
    server = await asyncio.start_server(handle_client, SERVER, PORT)
    log.info("[LISTENING] Server is listening on %s:%s", SERVER, PORT)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    log.info("[STARTING] async server is starting...")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("[STOPPED]")
