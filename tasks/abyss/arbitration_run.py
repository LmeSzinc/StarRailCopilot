"""Bounded attempts for unfinished Knights and the normal King."""
from module.logger import logger
from tasks.abyss.knight import KnightState
from tasks.abyss.rotation import PresetConflict, Rotation, configured_presets, team_combinations
from tasks.abyss.weekly import ActivityResult, ActivityStatus


class ArbitrationRun:
    """Keep protected Knight slots out of the rotation for this visit."""

    def __init__(self, scene, budget, results, runner, rotation):
        self.scene = scene
        self.budget = budget
        self.results = results
        self.runner = {'runner': runner} if runner is not None else {}
        self.rotation = rotation or Rotation(scene.config)
        self.presets = configured_presets(scene.config)
        self.limit = scene.config.Abyss_MaxRetry
        self.attempted = False
        self.pending_claim = False
        self.cleared = {index for index, stars in enumerate(self.progress.knights, 1) if stars}

    @property
    def progress(self):
        """Last board reading confirmed against the Guide."""
        return self.results[self.scene.storage]

    def _claim_pending(self):
        """Claim newly earned rewards on the board before risking the next battle."""
        if self.pending_claim:
            self.scene.claim_rewards(self.budget)
            self.pending_claim = False

    def _fight(self, key, candidates, lineup, **kwargs):
        before = self.progress
        self.attempted = True
        progress = self.scene.fight(self.budget, **kwargs, **self.runner)
        if progress is None:
            return False
        self.results[self.scene.storage] = progress
        self.rotation.advance(key, candidates, lineup)
        self.cleared.update(index for index, stars in enumerate(progress.knights, 1) if stars)
        if sum(progress.knights) > sum(before.knights) or progress.king > before.king:
            self.pending_claim = True
        return True

    def _knight_lineups(self, index):
        """Vary only pending slots. The editor also checks actual occupied portraits."""
        target = index - 1
        lineups = [self.presets]
        if self.rotation.enabled:
            for slot, preset in enumerate(self.presets):
                if slot + 1 in self.cleared or not preset or preset == self.presets[target]:
                    continue
                swapped = list(self.presets)
                swapped[target], swapped[slot] = preset, swapped[target]
                lineups.append(tuple(swapped))
        return list(dict.fromkeys(lineups))

    def _knight(self, index):
        key = f'Knight.{index}'
        candidates = self._knight_lineups(index)
        attempts = 0
        while attempts < self.limit:
            self.budget.check()
            lineup = self.rotation.choose(key, candidates, slot=index - 1)
            if not lineup:
                return ActivityStatus.BLOCKED
            self._claim_pending()
            state = self.scene.prepare_knight(index, lineup, self.budget, cleared=frozenset(self.cleared),
                                              rotation=self.rotation)
            if state is not KnightState.READY:
                self.scene.return_to_board(self.budget)
                if state is KnightState.INVALID:
                    candidates.remove(lineup)
                    continue
                if state is KnightState.CLEARED:
                    self.cleared.add(index)
                    return ActivityStatus.COMPLETED
                return ActivityStatus.INTERRUPTED
            if not self._fight(key, candidates, lineup, knight=index):
                return ActivityStatus.INTERRUPTED
            attempts += 1
            if index in self.cleared or self.scene.check_knight_clear(index, self.budget):
                self.cleared.add(index)
                self.presets = lineup
                return ActivityStatus.COMPLETED
        return ActivityStatus.EXHAUSTED

    def _king(self, preset):
        configured = configured_presets(self.scene.config)
        candidates = team_combinations((preset, *configured), 1, self.rotation.enabled)
        attempts = 0
        while attempts < self.limit:
            self.budget.check()
            lineup = self.rotation.choose('King', candidates)
            if not lineup:
                return ActivityStatus.BLOCKED
            self._claim_pending()
            try:
                ready = self.scene.prepare_king(lineup[0], self.budget)
            except PresetConflict as error:
                logger.warning(str(error))
                self.rotation.reject(error, lineup)
                self.scene.return_to_board(self.budget)
                continue
            if not ready:
                extreme = self.scene.king_extreme()
                self.scene.return_to_board(self.budget)
                return ActivityStatus.LOCKED if extreme else ActivityStatus.INTERRUPTED
            if not self._fight('King', candidates, lineup):
                return ActivityStatus.INTERRUPTED
            attempts += 1
            if self.progress.king:
                return ActivityStatus.COMPLETED
        return ActivityStatus.EXHAUSTED

    def play(self):
        """Recheck zero-star clears before allowing King entry.

        Returns:
            ActivityResult: Whether all applicable challenges finished safely.
        """
        status = ActivityStatus.COMPLETED
        for index in self.progress.remaining_knights():
            if index in self.cleared or not self.presets[index - 1]:
                continue
            outcome = self._knight(index)
            if outcome is ActivityStatus.INTERRUPTED:
                return ActivityResult(self.attempted, False, outcome)
            if outcome is not ActivityStatus.COMPLETED and status is not ActivityStatus.BLOCKED:
                status = outcome
        king = self.scene.config.AbyssTeam_KingPreset
        if len(self.cleared) == len(self.scene.cards) and not self.progress.king and king:
            status = self._king(king)
        completed = status not in (ActivityStatus.INTERRUPTED, ActivityStatus.BLOCKED)
        return ActivityResult(self.attempted, completed, status)
