"""Thematic reading paths through magic traditions, characters and factions."""

from .topic_collection_model import Collection
from .topic_factions import FACTIONS
from .topic_traditions import TRADITIONS


MOTIFS: tuple[Collection, ...] = (*TRADITIONS, *FACTIONS)
