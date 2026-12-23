import time
from dataclasses import dataclass, field
from typing import Optional
from config import MODELS


@dataclass
class Message:
    role: str
    content: str
    model: Optional[str] = None
    timestamp: float = field(default_factory=time.time)
    tokens_in: int = 0
    tokens_out: int = 0
    # "text" is a turn of the conversation. Any other kind (a command's run,
    # for one) belongs to the thread the user sees and is kept with it, but
    # is no turn a model is handed; what it carries stands in `data`.
    kind: str = "text"
    data: Optional[dict] = None


@dataclass
class Session:
    id: str
    started_at: float = field(default_factory=time.time)
    messages: list[Message] = field(default_factory=list)
    current_model: str = "qwen"
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    # when the last message came: what the list of sessions is ordered by
    updated_at: float = field(default_factory=time.time)
    # what the session is called once a model has named it; until then the
    # list shows how its first message begins (chat_archive.title_of)
    title: str = ""
    # the agent this session is a conversation with; empty for a chat with a model (agent_turns.py)
    agent: str = ""
    # the row of this session in bot_sessions, once it has one (chat_archive.py)
    row_id: Optional[int] = None

    def add_user_message(self, content: str):
        self.messages.append(Message(role="user", content=content))

    def add_assistant_message(self, content: str, model: str,
                               tokens_in: int = 0, tokens_out: int = 0):
        self.messages.append(Message(role="assistant", content=content,
                                      model=model, tokens_in=tokens_in,
                                      tokens_out=tokens_out))
        self.total_tokens_in += tokens_in
        self.total_tokens_out += tokens_out

    def get_history_for_llm(self, max_messages: int = 50) -> list[dict]:
        recent = [m for m in self.messages if m.kind == "text"][-max_messages:]
        # The Messages API requires the first turn to be the user's. With an
        # odd total the slice starts on an assistant turn, and because the
        # parity never changes, every later call of the session failed -
        # silently, as an empty bubble (review 5, B3).
        while recent and recent[0].role != "user":
            recent = recent[1:]
        return [{"role": m.role, "content": m.content} for m in recent]

    def get_total_cost(self) -> float:
        cost = 0.0
        for msg in self.messages:
            if msg.model and msg.model in MODELS:
                m = MODELS[msg.model]
                cost += (msg.tokens_in / 1_000_000) * m["cost_input_per_1m"]
                cost += (msg.tokens_out / 1_000_000) * m["cost_output_per_1m"]
        return round(cost, 4)


class SessionStore:
    def __init__(self):
        self.sessions: dict[str, Session] = {}

    def create(self, session_id: str) -> Session:
        session = Session(id=session_id)
        self.sessions[session_id] = session
        return session

    def get(self, session_id: str) -> Optional[Session]:
        return self.sessions.get(session_id)

    def get_or_create(self, session_id: str) -> Session:
        if session_id not in self.sessions:
            return self.create(session_id)
        return self.sessions[session_id]

    def delete(self, session_id: str):
        self.sessions.pop(session_id, None)


store = SessionStore()

# Per-session overrides of system prompt, temperature and max_tokens, keyed
# by session id; a session absent here runs on the defaults in sessions.py.
# Lives next to the store so process state has one owner (ADR-031): the
# session router writes it, the chat router reads it, nobody keeps a copy.
session_settings: dict[str, dict] = {}
