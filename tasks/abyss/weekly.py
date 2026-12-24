"""Weekly activity history affects scheduling order, never eligibility."""
from dataclasses import dataclass
from enum import Enum

from module.config.utils import get_server_next_monday_update
from tasks.abyss.budget import AbyssTimeout
from tasks.abyss.rotation import Rotation, configured_presets


class ActivityStatus(str, Enum):
    DISABLED = 'disabled'
    LOCKED = 'locked'
    COMPLETED = 'completed'
    EXHAUSTED = 'exhausted'
    BLOCKED = 'blocked'
    INTERRUPTED = 'interrupted'


@dataclass(frozen=True)
class ActivityResult:
    attempted: bool
    completed: bool
    status: ActivityStatus

    def interrupted(self):
        """Preserve battle participation if verification or reward collection fails."""
        return ActivityResult(self.attempted, False, ActivityStatus.INTERRUPTED)


class WeeklyRecord:
    """Keep a compact snapshot per activity and the next lineup per target."""

    def __init__(self, config):
        self.config = config
        self.period = self._period()
        saved = config.Abyss_WeeklyRecord
        if not isinstance(saved, dict) or saved.get('period') != self.period:
            saved = {}
        modes = saved.get('modes')
        self.modes = dict(modes) if isinstance(modes, dict) else {}
        self.teams = [*configured_presets(config), config.AbyssTeam_KingPreset]
        cursors = {}
        if config.AbyssTeam_RotateTeams and self.teams == saved.get('teams'):
            previous = saved.get('rotation')
            if isinstance(previous, dict):
                cursors = {key: value for key, value in previous.items() if type(value) is int and value >= 0}
        self.rotation = Rotation(config, cursors)

    def _period(self):
        return get_server_next_monday_update(self.config.Scheduler_ServerUpdate).date().isoformat()

    def ordered(self, activities):
        """Prioritize unvisited modes, then interrupted modes, with stable ties.

        Args:
            activities: Activity classes in default order.

        Returns:
            list: Every activity, including previously completed modes.
        """
        def _priority(activity):
            """Rank by the last visit for this period."""
            entry = self.modes.get(activity.storage)
            if not isinstance(entry, dict):
                return 0
            return 2 if entry.get('completed') else 1

        return sorted(activities, key=_priority)

    def save(self, name, result, progress):
        """Publish each visit before the next activity can time out.

        Args:
            name: Activity storage name.
            result: Outcome of this visit.
            progress: Last verified dashboard progress, if available.

        Raises:
            AbyssTimeout: A new week began during this visit.
        """
        if self.period != self._period():
            with self.config.multi_set():
                self.config.Abyss_WeeklyRecord = {}
            raise AbyssTimeout('Weekly reset during an activity')
        with self.config.multi_set():
            if progress is not None:
                getattr(self.config.stored, name).value = progress.display()
            if result.status is not ActivityStatus.DISABLED:
                self.modes[name] = dict(attempted=result.attempted, completed=result.completed,
                                        status=result.status.value)
            record = dict(period=self.period, modes=self.modes.copy())
            if self.rotation.enabled:
                record.update(teams=self.teams, rotation=self.rotation.cursors.copy())
            self.config.Abyss_WeeklyRecord = record
