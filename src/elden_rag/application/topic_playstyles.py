"""Curated playstyles, with item routes available only in the full local reader."""

from .topic_affliction import AFFLICTION
from .topic_ammunition import AMMUNITION
from .topic_arms import ARMS
from .topic_arts import ARTS
from .topic_blades import BLADES
from .topic_blessings import BLESSINGS
from .topic_casting import CASTING
from .topic_catalysts import CATALYSTS
from .topic_challenges import CHALLENGES
from .topic_close_combat import CLOSE_COMBAT
from .topic_consumables import CONSUMABLES
from .topic_elements import ELEMENTS
from .topic_faith_styles import FAITH_STYLES
from .topic_fire_thorns import FIRE_THORNS
from .topic_heavy_arms import HEAVY_ARMS
from .topic_journey import JOURNEY
from .topic_kits import KITS
from .topic_magic_builds import MAGIC_BUILDS
from .topic_melee import MELEE
from .topic_protection import PROTECTION
from .topic_provisions import PROVISIONS
from .topic_ranged import RANGED
from .topic_sidearms import SIDEARMS
from .topic_spellcraft import SPELLCRAFT
from .topic_spells import SPELLS
from .topic_survival import SURVIVAL
from .topic_techniques import TECHNIQUES
from .topic_tools import TOOLS
from .topic_weapon_styles import WEAPON_STYLES


PLAYSTYLES = (
    *MELEE, *ARTS, *AFFLICTION, *RANGED, *AMMUNITION, *TOOLS, *CONSUMABLES, *PROVISIONS,
    *SPELLS, *SPELLCRAFT, *MAGIC_BUILDS, *CATALYSTS, *FAITH_STYLES, *FIRE_THORNS,
    *TECHNIQUES, *CASTING, *KITS, *CHALLENGES, *ELEMENTS, *ARMS, *BLADES,
    *CLOSE_COMBAT, *WEAPON_STYLES, *HEAVY_ARMS, *SIDEARMS,
    *SURVIVAL, *PROTECTION, *JOURNEY, *BLESSINGS,
)
