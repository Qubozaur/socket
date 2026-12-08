# TCP Chat

A multi-user terminal chat built on raw TCP sockets in Python, with no frameworks and no external services.
The goal was to understand what higher-level tools (HTTP servers, WebSockets, message brokers) do under the hood:
framing messages on a byte stream, handling many clients at once and keeping shared state consistent.

## Features

- Many clients at once, in two server versions: one thread per client (`server.py`) or `asyncio` (`server_async.py`)
- Public messages, private messages (`/msg`), actions (`/me`, `/dance`)
- Nickname changes with duplicate detection
- The last 20 messages are sent to everyone who joins later
- The first user to connect becomes the admin and can kick others
- Colored output with timestamps in the client, logging on the server

## Protocol

TCP is a stream of bytes, not of messages, so one `recv()` can return half a message or two at once.
Every message is therefore sent as a **fixed 64-byte header with the payload length, followed by a JSON object**:

```
"30" + spaces up to 64 bytes | {"type": "chat", "text": "hi"}
```

The receiver reads exactly 64 bytes, then exactly as many bytes as the header says (`recv_exact`).
Messages larger than 64 KB, invalid JSON or anything that is not an object are rejected,
so a misbehaving client cannot crash the server.

Message types: `hello` (handshake with the nickname), `chat`, `command`, `quit` from the client;
`server`, `chat`, `action`, `private`, `users` and `history` from the server.

## Concurrency

All connected clients live in a shared dictionary guarded by a `threading.Lock`.
Joining, leaving, changing nicknames and broadcasting all take the lock,
so two threads never see the client list in an inconsistent state.

`server_async.py` is the same chat on `asyncio`, using the same protocol and working with the same client.
It runs in a single thread, so there are no locks: state only changes between `await`s.
Each client gets its own send queue with a background task that writes it to the socket.
A client that stops reading fills up its queue and gets disconnected, instead of blocking everyone else
like it does in the threaded version (where `sendall` runs while the lock is held).
It also disconnects clients that do not send `hello` within 10 seconds.

One thing I learned the hard way: `await reader.readexactly()` does not give control back to the event loop
when the data is already buffered. A client flooding messages kept the loop busy, so the send tasks never ran
and the queues overflowed. An `await asyncio.sleep(0)` after each message fixes it.

## Commands

| Command | Description |
|---|---|
| `/nick <new>` | Change your nickname |
| `/users` | List online users and the admin |
| `/msg <nick> <text>` | Private message |
| `/me <action>` | Action, e.g. `/me waves` |
| `/dance` | Dance |
| `/kick <nick>` | Disconnect a user (admin only) |
| `/help` | Show all commands |
| `/quit` | Leave the chat |

## Running

Requirements: Python 3.10+ and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
uv sync
uv run server.py     # in one terminal (or: uv run server_async.py)
uv run client.py     # in one or more other terminals
```

`SERVER` is the address the server binds to and the client connects to. Keep `127.0.0.1` to chat on one machine;
use your LAN address only on a trusted network, as the chat has no authentication or encryption.

## Ideas for next steps

- Tests for the protocol and both servers with `pytest`
- Rooms (`/join`, `/rooms`)
