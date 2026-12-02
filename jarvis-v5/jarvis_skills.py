"""jarvis_skills.py — Jarvis v5 skill registry (NEW in v5).

Every command skill Jarvis knows lives behind this registry instead of
a long if/elif chain in jarvis_brain.py. The brain still owns the
actual skill code (weather, wiki, alarms, ...); this module only owns
the *dispatch*: which skill matches a command, and in what order.

A skill is a dict:
    {"name": "weather",
     "triggers": <callable (low, command) -> bool>,
     "handler": <callable (command) -> reply string or None>}

- "name" is a short label, used only for debugging/logging.
- "triggers" is a predicate: low is the lower-cased stripped command,
  command is the original text. Return True when this skill should
  handle the command. Keep the predicate cheap and exact — the
  first matching skill wins, so order in the registry is the priority
  order (mode first, help last, plain chat after everything).
- "handler" does the work and returns the reply string. Return None
  to fall through to the next skill (rare — only when a skill matched
  by its trigger but cannot actually answer).

HOW TO ADD A NEW SKILL (one dict entry, no other changes):
    1. Write a handler function in jarvis_brain.py, e.g.
           def _skill_timer(command): ...
       and a predicate, e.g.
           def _match_timer(low, command):
               return low.startswith("set a timer")
    2. Register it in jarvis_brain.py's _build_skills() list, in the
       right priority position:
           register(SKILLS, "timer", _match_timer, _skill_timer)
    3. Done. ask_jarvis() will dispatch to it automatically, and
       plain chat still works for everything that matches nothing.

Nothing in this module imports jarvis_brain (that would be circular):
the brain builds the registry by passing its own functions in.
"""

# ---------------------------------------------------------------------------
# Registry helpers
# ---------------------------------------------------------------------------

def new_registry():
    """Return an empty skill registry (a plain list)."""
    return []


def register(registry, name, triggers, handler):
    """Add one skill to the registry. Returns the registry (so calls
    can be chained). `triggers` is a predicate (low, command) -> bool,
    `handler` is (command) -> reply string or None."""
    registry.append({"name": name, "triggers": triggers,
                     "handler": handler})
    return registry


def dispatch(registry, command):
    """Run the first skill whose triggers match. Returns the reply
    string, or None when no skill matched (the caller then falls back
    to plain LLM chat). A handler returning None falls through to the
    next matching skill."""
    low = (command or "").lower().strip()
    for skill in registry:
        try:
            matched = skill["triggers"](low, command)
        except Exception:
            matched = False
        if not matched:
            continue
        try:
            reply = skill["handler"](command)
        except Exception:
            reply = None
        if reply is not None:
            return reply
    return None
