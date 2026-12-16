"""Kinds of message more than one home module sends (`themi.channels.kinds`, AR5b)."""

from themi.channels.kinds import MessageKind

RECIPES_MESSAGE = MessageKind("recipes", "receptivity", held_by=("trip",))
TAKEOUT_MESSAGE = MessageKind("takeout", "receptivity", held_by=("burnout", "trip"))
