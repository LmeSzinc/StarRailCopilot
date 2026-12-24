from dataclasses import dataclass
from time import monotonic


class AbyssTimeout(TimeoutError):
    """End the current operation without charging a failed battle."""


class AbyssBattleTimeout(AbyssTimeout):
    """Combat is still active. Normal map and editor exits are not available."""


@dataclass(frozen=True)
class AbyssBudget:
    end: float

    @classmethod
    def seconds(cls, seconds):
        """Start a budget shared by the challenge's screen operations.

        Args:
            seconds (int | float): Duration from now, measured on the monotonic clock.

        Returns:
            AbyssBudget: Absolute monotonic deadline.
        """
        return cls(monotonic() + seconds)

    def expired(self):
        """Whether the shared deadline has passed."""
        return monotonic() >= self.end

    def check(self):
        """Check the shared clock before beginning another operation.

        Raises:
            AbyssTimeout: If the shared deadline has passed.
        """
        if self.expired():
            raise AbyssTimeout('Abyss run reached its deadline')

    def limited(self, seconds):
        """Limit an operation without extending the task's original deadline.

        Args:
            seconds (int | float): Maximum duration of the nested operation.

        Returns:
            AbyssBudget: Absolute monotonic deadline.
        """
        return AbyssBudget(min(self.end, monotonic() + seconds))

    def frames(self, ui, limit, skip_first_screenshot=True):
        """Iterate screenshots until the earlier of the task and operation deadlines.

        Args:
            ui (ModuleBase): Active screen controller.
            limit (int | float): Maximum seconds for this screen operation.
            skip_first_screenshot (bool): Reuse the last image on the first iteration.

        Yields:
            np.ndarray: Current screenshot.

        Raises:
            AbyssTimeout: If the shared deadline or per-screen timer is reached.
        """
        step = self.limited(limit)
        for image in ui.loop(skip_first=skip_first_screenshot):
            if step.expired():
                raise AbyssTimeout('Abyss operation reached its deadline')
            yield image
