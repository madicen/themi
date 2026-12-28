"""CR19: what Themi can do with what it's sent, or make, as modules of the "capability" kind.

- `voice_notes`: voice notes are transcribed and treated like text. Without it, a voice
  note gets a word that typing works.
- `pictures`: pictures sent in chat are looked at (a member's backend must take images).
  Without it, a picture gets a word that describing it in text works, and reading a recipe
  from a picture isn't offered.
- `image_generation`: Themi makes pictures (guided steps' pictures), with a picture model
  set up on the AI page under its own key. Without it, step pictures and the tools that
  make or send them aren't offered.
"""

from __future__ import annotations

from themi.core.capabilities import IMAGE_GENERATION, PICTURES, VOICE_NOTES
from themi.modules import STAYS_HOME, Module, ModuleContext, Said, icons
from themi.modules.groups import VOICE_AND_PICTURES


class CapabilityModule(Module):
    kind = "capability"

    def install(self, ctx: ModuleContext) -> None:
        ctx.capability(self.name)


class VoiceNotesModule(CapabilityModule):
    """Voice notes, transcribed."""

    name = VOICE_NOTES
    title = "Voice notes"
    group = VOICE_AND_PICTURES
    icon = icons.MICROPHONE
    summary = "Themi listens to voice notes and writes them down."
    outside = STAYS_HOME
    sample = (
        Said("(a voice note, 0:12)", me=True),
        Said(
            'You said: "We need a birthday card for Nana, and stamps." Both are on Things to Buy.'
        ),
    )


class PicturesModule(CapabilityModule):
    """Pictures sent in chat, looked at."""

    name = PICTURES
    title = "Pictures in chat"
    group = VOICE_AND_PICTURES
    icon = icons.CAMERA
    summary = "Themi looks at pictures people send it."
    outside = STAYS_HOME
    sample = (
        Said("(a photo of a school flyer)", me=True),
        Said("That's the spring fair, Saturday the 14th from 10 to 2. Want it on the calendar?"),
        Said("yes please", me=True),
    )


class ImageGenerationModule(CapabilityModule):
    """Pictures made by a picture model (its own key, on the AI page)."""

    name = IMAGE_GENERATION
    title = "Making pictures"
    group = VOICE_AND_PICTURES
    icon = icons.WAND
    summary = "Themi can make pictures with a picture model."
    outside = STAYS_HOME
