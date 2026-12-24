"""Order saved lineups and remember only confirmed conflicts for one run."""
from itertools import combinations, permutations


class PresetError(ValueError):
    """A saved lineup cannot be applied safely."""


class PresetConflict(PresetError):
    """A missing preset, a shared character, or a conflict with a protected team."""

    def __init__(self, message, *presets):
        super().__init__(message)
        self.presets = frozenset(presets)


def team_combinations(presets, count, rotate):
    """Try both orders of each pair before introducing the next pair.

    Args:
        presets: Configured presets in preference order.
        count: Required number of teams.
        rotate: Whether to vary the order and substitutes.

    Returns:
        list[tuple]: Complete lineups only.
    """
    unique = tuple(dict.fromkeys(number for number in presets if number))
    if len(unique) < count:
        return []
    if not rotate:
        return [unique[:count]]
    return [order for group in combinations(unique, count) for order in permutations(group)]


def configured_presets(config):
    """Read all three slots, retaining disabled slots for Knight indexing.

    Args:
        config: Active task configuration.

    Returns:
        tuple: Saved team numbers in configuration order.
    """
    return config.AbyssTeam_Team1Preset, config.AbyssTeam_Team2Preset, config.AbyssTeam_Team3Preset


class Rotation:
    """Share conflicts across targets without persisting them between runs."""

    def __init__(self, config, cursors=None):
        self.enabled = getattr(config, 'AbyssTeam_RotateTeams', False) is True
        self.cursors = cursors if cursors is not None else {}
        self.conflicts = set()

    def allows(self, lineup):
        """Reject only conflicts between presets that are actually being applied.

        Args:
            lineup: Presets to apply to editable slots.

        Returns:
            bool: Whether the proposed group avoids all known conflicts.
        """
        return not any(group.issubset(lineup) for group in self.conflicts)

    def choose(self, key, candidates, slot=None):
        """Find the next valid lineup without spending an attempt.

        Args:
            key: Activity and target identifier.
            candidates: Ordered lineups for this target.
            slot: Target slot when the other occupied teams are still unknown.

        Returns:
            tuple | None: A valid lineup or None if the pool is exhausted.
        """
        start = self.cursors.get(key, 0) if self.enabled else 0
        for offset in range(len(candidates)):
            lineup = candidates[(start + offset) % len(candidates)]
            if self.allows(lineup if slot is None else (lineup[slot],)):
                return lineup
        return None

    def advance(self, key, candidates, lineup):
        """Start the next attempt after the lineup that actually fought.

        Args:
            key: Activity and target identifier.
            candidates: Ordered lineups for this target.
            lineup: Selected lineup.
        """
        if self.enabled:
            self.cursors[key] = (candidates.index(lineup) + 1) % len(candidates)

    def reject(self, error, lineup):
        """Discard every permutation containing the confirmed conflict.

        Args:
            error: Failed preparation with optional conflicting preset numbers.
            lineup: Fallback group when the precise pair is unknown.
        """
        conflict = getattr(error, 'presets', None)
        self.conflicts.add(conflict if conflict and conflict.issubset(lineup) else frozenset(lineup))
