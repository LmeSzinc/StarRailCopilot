from dataclasses import dataclass

from module.config.utils import get_server_next_monday_update
from module.exception import GameNotRunningError
from module.logger import logger, save_error_log
from tasks.abyss.arbitration import AnomalyArbitration
from tasks.abyss.assets.assets_abyss_stage import REGULAR_MODE
from tasks.abyss.budget import AbyssBattleTimeout, AbyssBudget, AbyssTimeout
from tasks.abyss.challenge import AbyssChallenge
from tasks.abyss.preparation import PresetError
from tasks.apocalyptic_shadow.stage import ApocalypticShadow
from tasks.base.page import page_main
from tasks.forgotten_hall.memory_of_chaos import MemoryOfChaos
from tasks.pure_fiction.stage import PureFiction


@dataclass(frozen=True)
class Target:
    floor: int
    starward: bool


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

    def select_target(self, scene, progress, team3):
        """Try Starward Mode on the final floor only with a third preset.

        Args:
            scene: Activity UI to navigate and select a stage in.
            progress: Latest guide progress for this activity.
            team3: Configured third preset number, or 0 when disabled.

        Returns:
            Target | None: Selected floor and mode, or None when unavailable.

        Pages:
            in: page_guide or page_main
            out: selected stage or activity home
        """
        if not scene.goto_home():
            return None
        last = progress.total // 3
        if progress.stars == progress.total:
            floor = last
            starward = True
        else:
            floor = scene.first_unfinished()
            if not floor:
                return None
            starward = bool(floor == last and team3 and scene.appear(REGULAR_MODE))
        if starward and not scene.set_starward(True):
            return None
        if scene.select_stage(floor):
            return Target(floor, starward)
        return None

    def fight_group(self, scene, progress, budget):
        """Count a run only after re-reading its scores in the same week.

        Args:
            scene: Activity UI being challenged.
            progress: Confirmed starting progress from the Guide.
            budget: Shared deadline for this weekly run.

        Returns:
            tuple: Latest confirmed progress and whether retries ran out.

        Pages:
            in: page_guide
            out: page_guide or page_main
        """
        teams = (self.config.AbyssTeam_Team1Preset, self.config.AbyssTeam_Team2Preset)
        team3 = self.config.AbyssTeam_Team3Preset
        attempts = {}
        while not progress.should_skip(team3):
            budget.check()
            target = self.select_target(scene, progress, team3)
            if not target:
                self.leave_stage(scene)
                logger.warning('No accessible stage could be confirmed')
                return None, False
            if attempts.get(target, 0) >= self.config.Abyss_MaxRetry:
                self.leave_stage(scene)
                return progress, True
            logger.info(f'Challenge {scene.storage} floor {target.floor} (starward={target.starward})')
            try:
                budget.check()
                self.run_stage(scene, (*teams, team3) if target.starward else teams, budget)
            except PresetError as error:
                logger.warning(str(error))
                self.leave_stage(scene)
                if not target.starward:
                    return self.read_group(scene), False
                team3 = 0
                continue
            after = self.read_group(scene)
            if after is None or after.week_end != progress.week_end:
                return after, False
            attempts[target] = attempts.get(target, 0) + 1
            if target.starward and after.stars < after.total:
                # Finish regular stars before attempting the extra goal again.
                team3 = 0
            elif after == progress and attempts[target] >= self.config.Abyss_MaxRetry:
                return after, True
            progress = after
        return progress, False

    def run_activity(self, scene, budget, results, exhausted):
        """Read even disabled activities, but only play and claim enabled ones.

        Args:
            scene: Activity UI to process.
            budget: Shared deadline for this weekly run.
            results: Pending dashboard values keyed by storage name.
            exhausted: Per-activity exhausted progress records.

        Returns:
            bool: True when this activity completed or is disabled.

        Pages:
            in: page_main
            out: page_main
        """
        name = scene.storage
        logger.hr(name, level=2)
        progress = self.read_group(scene)
        results[name] = progress
        enabled = getattr(self.config, 'Abyss_' + name)
        if not enabled or progress is None:
            scene.ui_ensure(page_main)
            return not enabled

        if (not progress.should_skip(self.config.AbyssTeam_Team3Preset)
                and exhausted.get(name) != progress.record()):
            exhausted.pop(name, None)
            progress, spent = self.fight_group(scene, progress, budget)
            if progress is not None:
                results[name] = progress
                if spent:
                    exhausted[name] = progress.record()

        # A player may have finished the stage manually without claiming rewards.
        budget.check()
        if not scene.goto_home():
            scene.ui_ensure(page_main)
            return False
        try:
            scene.claim_rewards(budget)
        finally:
            if scene.on_home():
                scene.leave_mode()
        return progress is not None

    def run_activities(self, budget, results, exhausted):
        """Keep each activity's last good score if another one times out.

        Args:
            budget: Shared deadline for this weekly run.
            results: Pending dashboard values keyed by storage name.
            exhausted: Per-activity exhausted progress records.

        Returns:
            bool: True when all enabled activities finished without timeout.
        """
        complete = True
        for cls in self.activities:
            budget.check()
            scene = cls(self.config, device=self.device)
            try:
                custom = getattr(type(scene), 'run_weekly', None)
                if custom is not None:
                    ok = custom(scene, budget, results, runner=self)
                else:
                    ok = self.run_activity(scene, budget, results, exhausted)
                if not ok:
                    complete = False
            except AbyssBattleTimeout:
                raise
            except AbyssTimeout as error:
                logger.warning(str(error))
                save_error_log(config=self.config, device=self.device)
                complete = False
                self.leave_stage(scene)
        return complete

    def run(self):
        """Publish partial progress without rescheduling a crashed task.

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
        exhausted = self.config.Abyss_Exhausted.copy()
        results = {}
        complete = False
        try:
            complete = self.run_activities(budget, results, exhausted)
        except AbyssBattleTimeout as error:
            logger.warning(str(error))
            save_error_log(config=self.config, device=self.device)
            self.config.task_call('Restart')
        except AbyssTimeout as error:
            logger.warning(str(error))
        finally:
            with self.config.multi_set():
                for name, progress in results.items():
                    if progress is not None:
                        getattr(self.config.stored, name).value = progress.display()
                if exhausted != self.config.Abyss_Exhausted:
                    self.config.Abyss_Exhausted = exhausted

        if complete:
            logger.info('Treasures Lightward completed, delaying to next Monday')
            monday = get_server_next_monday_update(self.config.Scheduler_ServerUpdate)
            self.config.task_delay(target=monday, task='Abyss')
        else:
            logger.info('Treasures Lightward incomplete, delaying to next server update')
            self.config.task_delay(server_update=True, task='Abyss')
