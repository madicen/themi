"""Kinds of message more than one Google module sends (`themi.channels.kinds`, AR5b)."""

from themi.channels.kinds import MessageKind

# F42b (Erin, bug #204): a time-sensitive email alert waits out burnout mode; an urgent one
# is `urgent`, which no pause holds.
EMAIL_MESSAGE = MessageKind("email", "receptivity", held_by=("burnout",), private=True)
