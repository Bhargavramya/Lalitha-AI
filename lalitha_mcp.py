"""
Lalitha connector for Claude (MCP server).
The Claude desktop app starts this program; it talks to the running Lalitha on this PC
(http://127.0.0.1:8765) using a private token, so Claude can use Lalitha's customers,
events, saved chats and skills. Lalitha must be running.
"""
import json
from pathlib import Path

import requests
from mcp.server.fastmcp import FastMCP

APP = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8765/local/"
mcp = FastMCP("Lalitha")


def call(_tool, **body):
    try:
        token = (APP / "data" / "local_token.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return {"error": "Lalitha is not running on this PC. Open Lalitha from the Desktop first."}
    try:
        r = requests.post(BASE + _tool, json=body, headers={"X-Lalitha-Token": token}, timeout=200,
                          proxies={"http": None, "https": None})
        return r.json()
    except requests.ConnectionError:
        return {"error": "Lalitha is not running on this PC. Open Lalitha from the Desktop first."}
    except Exception as e:
        return {"error": str(e)}


def out(x):
    return json.dumps(x, ensure_ascii=False, indent=1, default=str)


@mcp.tool()
def lalitha_status() -> str:
    """Check that Lalitha (the user's assistant on their Windows PC) is running; shows counts."""
    return out(call("status"))


@mcp.tool()
def find_customers(query: str = "") -> str:
    """Search Lalitha Event Decors customers/leads by name, phone, event or venue. Empty = latest 20."""
    return out(call("customers", query=query))


@mcp.tool()
def add_customer(name: str, phone: str = "", event: str = "", date: str = "", venue: str = "",
                 notes: str = "") -> str:
    """Save a new customer/lead in Lalitha. date like '12 Dec 2026'. phone = 10-digit Indian mobile."""
    return out(call("customer_add", name=name, phone=phone, event=event, date=date, venue=venue, notes=notes))


@mcp.tool()
def upcoming_events(days: int = 60) -> str:
    """List upcoming events and bookings (from events and customers with dates) for the next N days."""
    return out(call("events", days=days))


@mcp.tool()
def add_event(title: str, date: str, venue: str = "") -> str:
    """Add an event/booking to Lalitha's calendar. date like '23 Feb 2027'."""
    return out(call("event_add", title=title, date=date, venue=venue))


@mcp.tool()
def search_saved_chats(query: str = "") -> str:
    """Search the user's saved Lalitha conversations (titles and text). Empty = most recent."""
    return out(call("chats", query=query))


@mcp.tool()
def read_saved_chat(chat_id: str) -> str:
    """Read the messages of one saved Lalitha conversation (use an id from search_saved_chats)."""
    return out(call("chat_read", id=chat_id))


@mcp.tool()
def ask_lalitha(text: str, speak_on_pc: bool = False) -> str:
    """Send a command or question to Lalitha exactly as if the user typed it, and return her answer.
    Use for her skills: 'quotation for Ravi: backdrop 15000, marigold 20 at 450 each, with GST',
    'remind me at 5 pm to call Ravi', 'set a timer for 10 minutes', 'find the radisson quotation pdf',
    'system status', 'take a screenshot', 'read my notes', 'what are my reminders', '18% GST on 25000'.
    The conversation is saved in a new chat titled 'From Claude: ...'."""
    return out(call("ask", text=text, speak=speak_on_pc))


@mcp.tool()
def speak_on_pc(text: str) -> str:
    """Make Lalitha say something out loud on the user's PC speakers."""
    return out(call("speak", text=text))


if __name__ == "__main__":
    mcp.run()
