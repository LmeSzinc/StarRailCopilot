from dataclasses import dataclass

from module.config.utils import get_server_next_monday_update
from module.exception import GameNotRunningError
from module.logger import logger, save_error_log
from tasks.abyss.arbitration import AnomalyArbitration
from tasks.abyss.assets.assets_abyss_stage import REGULAR_MODE
from tasks.abyss.budget import AbyssBattleTimeout, AbyssBudget, AbyssTimeout
from tasks.abyss.challenge import AbyssChallenge
from tasks.abyss.rotation import PresetError, configured_presets, team_combinations
from tasks.abyss.weekly import ActivityResult, ActivityStatus, WeeklyRecord
from tasks.apocalyptic_shadow.stage import ApocalypticShadow
from tasks.base.page import page_main
from tasks.forgotten_hall.memory_of_chaos import MemoryOfChaos
from tasks.pure_fiction.stage import PureFiction


@dataclass(frozen=True)
class Target:
    floor: int
    starward: bool


def _improved(before, after):
    """Whether an attempt increased regular stars or earned a Prismatic Star."""
    return after.stars > before.stars or (after.prismatic_star and not before.prismatic_star)


class Abyss(AbyssChallenge):
    activities = (MemoryOfChaos, PureFiction, ApocalypticShadow, AnomalyArbitration)

    @staticmethod
    def read_group(scene):
        """Keep the guide open for the next activity or teleport.

        Args:
            scene: Activity UI whose guide progress should be read.

        Returns:
            AbyssProgress | None: Current activity progress, or None if unavailable.

        Pages:
            in: page_main or page_guide
            out: page_guide
        """
        if scene.open_guide():
            return scene.read_mode()
        return None

    def select_target(self, scene, progress, team3, exhausted=()):
        """Select the highest playable floor, keeping final-stage modes independent.

        Args:
            scene: Activity UI to navigate.
            progress: Latest confirmed guide progress.
            team3: Third preset, or zero when Starward Mode is disabled.
            exhausted: Targets finished for this run.

        Returns:
            Target | None: Highest available target, or None after a complete scan.

        Pages:
            in: page_guide or page_main
            out: activity home in the requested mode
        """
        if not scene.goto_home():
            raise AbyssTimeout(f'Cannot reach {scene.storage}')
        last = progress.total // 3
        allow_extra = team3 and not progress.prismatic_star and Target(last, True) not in exhausted
        if progress.stars == progress.total:
            if not allow_extra:
                return None
            floor = last
            starward = True
        else:
            excluded = {target.floor for target in exhausted if not target.starward}
            floor = scene.highest_unfinished(exclude=excluded)
            if floor is None:
                return None
            starward = bool(floor == last and allow_extra and scene.appear(REGULAR_MODE))
        if starward and not scene.set_starward(True):
            raise AbyssTimeout('Cannot switch to Starward Mode')
        return Target(floor, starward)

    def _attempt(self, scene, budget, target, rotation):
        """Try one lineup. Invalid presets are pruned before re-entering the editor."""
        count = 3 if target.starward else 2
        candidates = team_combinations(configured_presets(self.config), count, rotation.enabled)
        key = f'{scene.storage}.{target.floor}.{count}'
        lineup = rotation.choose(key, candidates)
        if not lineup:
            return ActivityStatus.BLOCKED
        logger.info(f'Challenge {key} with {lineup}')
        budget.check()
        if not scene.select_stage(target.floor):
            raise AbyssTimeout(f'Cannot select {scene.storage} floor {target.floor}')
        try:
            self.run_stage(scene, lineup, budget)
        except PresetError as error:
            logger.warning(str(error))
            self.leave_stage(scene)
            rotation.reject(error, lineup)
            if rotation.choose(key, candidates) is None:
                return ActivityStatus.BLOCKED
            return None
        rotation.advance(key, candidates, lineup)
        return ActivityStatus.COMPLETED

    def fight_group(self, scene, progress, budget, results, rotation):
        """Spend a separate per-run allowance on each floor and mode.

        Args:
            scene: Activity being challenged.
            progress: Confirmed starting progress.
            budget: Shared deadline.
            results: Last good progress for each activity.
            rotation: Run-local lineup conflicts and weekly ordering.

        Returns:
            ActivityResult: Challenge outcome before rewards.
        """
        attempts, exhausted = {}, set()
        attempt_limit = self.config.Abyss_MaxRetry
        team3 = self.config.AbyssTeam_Team3Preset
        starward_pool = team_combinations(configured_presets(self.config), 3, rotation.enabled) if team3 else []
        disable_starward = blocked = pending_claim = False
        while not progress.should_skip(0 if disable_starward else team3):
            budget.check()
            last = progress.total // 3
            if team3 and not disable_starward and rotation.choose(f'{scene.storage}.{last}.3', starward_pool) is None:
                disable_starward = True
                exhausted.add(Target(last, True))
                continue
            target = self.select_target(scene, progress, 0 if disable_starward else team3, exhausted)
            if target is None:
                break
            if target in exhausted:
                raise AbyssTimeout('Stage selection returned an excluded target')
            if pending_claim:
                scene.claim_rewards(budget)
                pending_claim = False
            state = self._attempt(scene, budget, target, rotation)
            if state is None:
                continue
            if state is ActivityStatus.BLOCKED:
                exhausted.add(target)
                if target.starward:
                    disable_starward = True
                else:
                    blocked = True
                continue
            attempts[target] = attempts.get(target, 0) + 1
            after = self.read_group(scene)
            if after is None or after.week_end != progress.week_end:
                return ActivityResult(True, False, ActivityStatus.INTERRUPTED)
            pending_claim = pending_claim or _improved(progress, after)
            progress = results[scene.storage] = after
            if attempts[target] >= attempt_limit:
                exhausted.add(target)
            if target.starward and after.stars < after.total:
                disable_starward = True
        if blocked:
            return ActivityResult(bool(attempts), False, ActivityStatus.BLOCKED)
        if exhausted and not progress.should_skip(team3):
            return ActivityResult(bool(attempts), True, ActivityStatus.EXHAUSTED)
        return ActivityResult(bool(attempts), True, ActivityStatus.COMPLETED)

    def run_activity(self, scene, budget, results, rotation):
        """Refresh regular mode scores and verify rewards and exit for enabled modes.

        Args:
            scene: Activity to process.
            budget: Shared deadline.
            results: Latest confirmed progress by storage name.
            rotation: Run-local conflicts and weekly ordering.

        Returns:
            ActivityResult: Outcome including the reward and exit checks.

        Pages:
            in: page_main
            out: page_main
        """
        name = scene.storage
        logger.hr(name, level=2)
        progress = results[name] = self.read_group(scene)
        if not getattr(self.config, 'Abyss_' + name):
            scene.ui_ensure(page_main)
            return ActivityResult(False, True, ActivityStatus.DISABLED)
        if progress is None:
            scene.ui_ensure(page_main)
            return ActivityResult(False, False, ActivityStatus.INTERRUPTED)
        result = self.fight_group(scene, progress, budget, results, rotation)
        budget.check()
        if not scene.goto_home():
            scene.ui_ensure(page_main)
            return result.interrupted()
        try:
            claimed = scene.claim_rewards(budget)
        finally:
            left = scene.leave_mode()
        if not claimed or not left:
            return result.interrupted()
        return result

    def run_activities(self, budget):
        """Persist each mode even when a later visit fails.

        Args:
            budget: Shared deadline for this run.

        Returns:
            bool: True when all enabled activities finished.
        """
        history = WeeklyRecord(self.config)
        results = {}
        complete = True
        for cls in history.ordered(self.activities):
            budget.check()
            scene = cls(self.config, device=self.device)
            result = ActivityResult(False, False, ActivityStatus.INTERRUPTED)
            try:
                custom = getattr(type(scene), 'run_weekly', None)
                if custom is not None:
                    result = custom(scene, budget, results, runner=self, rotation=history.rotation)
                else:
                    result = self.run_activity(scene, budget, results, history.rotation)
            except AbyssBattleTimeout:
                result = ActivityResult(True, False, ActivityStatus.INTERRUPTED)
                raise
            except AbyssTimeout as error:
                logger.warning(str(error))
                save_error_log(config=self.config, device=self.device)
                self.leave_stage(scene)
            finally:
                history.save(scene.storage, result, results.get(scene.storage))
            if not result.completed:
                complete = False
        return complete

    def run(self):
        """Schedule the next visit after all enabled modes report their outcome.

        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('Abyss', level=1)
        if not self.device.app_is_running():
            raise GameNotRunningError('Start the game before running Treasures Lightward')
        if self.config.Abyss_MaxRetry <= 0 or self.config.Abyss_MaxMinutes <= 0:
            logger.warning('Set a positive time and attempt limit for Treasures Lightward')
            self.config.task_delay(server_update=True, task='Abyss')
            return
        budget = AbyssBudget.seconds(self.config.Abyss_MaxMinutes * 60)
        complete = False
        try:
            complete = self.run_activities(budget)
        except AbyssBattleTimeout as error:
            logger.warning(str(error))
            save_error_log(config=self.config, device=self.device)
            self.config.task_call('Restart')
        except AbyssTimeout as error:
            logger.warning(str(error))
        finally:
            self._schedule(complete)

    def _schedule(self, complete):
        """Retry interrupted visits at the next daily reset."""
        if complete:
            logger.info('Treasures Lightward completed, delaying to next Monday')
            monday = get_server_next_monday_update(self.config.Scheduler_ServerUpdate)
            self.config.task_delay(target=monday, task='Abyss')
        else:
            logger.info('Treasures Lightward incomplete, delaying to next server update')
            self.config.task_delay(server_update=True, task='Abyss')
