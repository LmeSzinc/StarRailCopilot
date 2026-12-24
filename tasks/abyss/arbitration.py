"""Anomaly Arbitration records in the Treasures Lightward guide."""
from dataclasses import dataclass

from module.logger import logger
from module.ocr.ocr import DigitCounter
from tasks.abyss.arbitration_run import ArbitrationRun
from tasks.abyss.assets import assets_abyss_arbitration as Board
from tasks.abyss.assets.assets_abyss_prep import PRESET_SELECTED, PRESET_TAB
from tasks.abyss.budget import AbyssTimeout
from tasks.abyss.king import KingMixin, handle_king_warning, king_result
from tasks.abyss.knight import (
    KNIGHT_CARDS, KNIGHT_LAYOUT, KNIGHT_STAR_MATCH, KnightPreparation, KnightState, knight_detail,
    knight_record, knight_result,
)
from tasks.abyss.rotation import PresetConflict, PresetError
from tasks.abyss.ui import AbyssUI, click_matched
from tasks.abyss.weekly import ActivityResult, ActivityStatus
from tasks.base.assets.assets_base_page import BACK, CLOSE
from tasks.base.assets.assets_base_popup import POPUP_CANCEL, POPUP_CONFIRM
from tasks.base.page import page_main

GUIDE_EMPTY_FRAMES = 3


def handle_season_update(ui):
    """Continue through the one-time welcome page to reach the board.

    Args:
        ui: Current login or activity screen.

    Returns:
        bool: True on the welcome page, including during cooldown.

    Pages:
        in: season welcome
        out: welcome or board
    """
    if (ui.appear(Board.ARBITRATION_TEAM) and ui.appear(Board.ARBITRATION_ACCEPT)
            and not ui.appear(CLOSE) and not ui.appear(BACK) and not ui.appear(Board.ARBITRATION_GIFT)):
        click_matched(ui, Board.ARBITRATION_ACCEPT, interval=2)
        return True
    return False


@dataclass(frozen=True)
class ArbitrationProgress:
    knights: tuple
    king: int

    def display(self):
        """Show the independent Knight and King totals."""
        return f'{sum(self.knights)}/9, {self.king}/3'

    def remaining_knights(self):
        """A recorded star proves a clear. Zero stars require the goal check."""
        return [index for index, score in enumerate(self.knights, 1) if score == 0]


class AnomalyArbitration(KingMixin, AbyssUI):
    home = Board.ARBITRATION_HOME
    intro = Board.ARBITRATION_INTRO
    reward_gift = Board.ARBITRATION_GIFT
    reward_stage_count = 3
    storage = 'AnomalyArbitration'
    cards = KNIGHT_CARDS
    regular_editor = KNIGHT_LAYOUT
    final_actions = (
        Board.KNIGHT_EXIT, Board.ARBITRATION_RETURN, Board.KING_RETURN, Board.KING_NOTICE_STAR,
    )

    def run_weekly(self, budget, results, runner=None, rotation=None):
        """Verify the board, challenges, reward tabs and return to the world.

        Args:
            budget: Remaining weekly task time.
            results: Latest confirmed dashboard progress.
            runner: Shared combat and settlement handler.
            rotation: Run-local conflicts and weekly ordering.

        Returns:
            ActivityResult: Outcome of this visit.
        """
        if not self.config.Abyss_AnomalyArbitration:
            return ActivityResult(False, True, ActivityStatus.DISABLED)
        logger.hr(self.storage, level=2)
        budget.check()
        progress = self.visit(budget)
        if progress is ActivityStatus.LOCKED:
            return ActivityResult(False, True, ActivityStatus.LOCKED)
        if not isinstance(progress, ArbitrationProgress):
            return ActivityResult(False, False, ActivityStatus.INTERRUPTED)
        results[self.storage] = progress
        result = ActivityResult(False, True, ActivityStatus.COMPLETED)
        try:
            if progress.remaining_knights() or not progress.king:
                result = self.play_unfinished(budget, results, runner, rotation)
            if result.status is ActivityStatus.INTERRUPTED or not self.on_home():
                return result.interrupted()
            claimed = self.claim_rewards(budget)
        finally:
            left = self.on_home() and self.leave_mode()
        return result if claimed and left else result.interrupted()

    def on_home(self):
        """Accept either the seasonal board crest or all three Knight cards."""
        return (self.appear(Board.ARBITRATION_GIFT) and self.appear(CLOSE)
                and not self.appear(Board.ARBITRATION_TEAM)
                and (self.appear(Board.ARBITRATION_HOME)
                     or all(self.appear(card) for card in self.cards)))

    def intro_appear(self):
        """Recognize either the Knight or King stage introduction.

        Returns:
            bool: True when any Arbitration intro banner is visible.
        """
        return super().intro_appear() or self.appear(Board.KING_INTRO)

    def handle_intro(self):
        """Dismiss the recognized Knight or King introduction.

        Returns:
            bool: True when an intro overlay was clicked.
        """
        return (super().handle_intro()
                or self.appear_then_click(Board.KING_INTRO, interval=2))

    def match_settlement(self, ui):
        """Recognize Knight or King settlement actions on the current screen.

        Args:
            ui: Active screen controller.

        Returns:
            ButtonWrapper | None: Recognized settlement action, or None.
        """
        return knight_result(ui) or king_result(ui)

    def defeat_vetoed(self, ui):
        """Veto defeat when the Knight victory star marker is visible.

        Args:
            ui: Active screen controller.

        Returns:
            bool: True when Knight victory markers are present.
        """
        return ui.match_template_luma(Board.KNIGHT_OBJECTIVE_MET)

    def handle_recovery(self, ui):
        """Handle Anomaly Arbitration warning and new-season dialogs on login.

        Args:
            ui: Login recovery controller.

        Returns:
            bool: True when an Anomaly Arbitration dialog was handled.
        """
        if handle_king_warning(ui):
            return True
        if ui.config.cross_get('Abyss.Abyss.AnomalyArbitration', default=False):
            return handle_season_update(ui)
        return False

    def handle_leave(self):
        """Leave Arbitration subpanels back toward the board or world.

        Returns:
            bool: True when an Arbitration subpanel or non-exit popup was handled.

        Pages:
            in: Arbitration team selection, effect panel or popup
            out: current panel or its parent
        """
        if handle_king_warning(self) or handle_season_update(self):
            return True
        if self.appear(POPUP_CANCEL):
            click_matched(self, POPUP_CANCEL)
            return True
        if self.appear(POPUP_CONFIRM):
            return True
        if (self.appear(PRESET_SELECTED) or self.appear(PRESET_TAB)
                or self.appear(Board.ARBITRATION_TEAM) or self.match_template_luma(Board.KING_QUADRANT)):
            self.handle_back()
            return True
        return False

    def play_unfinished(self, budget, results, runner=None, rotation=None):
        """Challenge unfinished Knights and the normal King.

        Args:
            budget: Shared deadline for all remaining stages.
            results: Dashboard entries to refresh after each attempt.
            runner: Shared combat and settlement handler.
            rotation: Run-local conflicts and weekly ordering.

        Returns:
            ActivityResult: Challenge outcome before rewards.
        """
        return ArbitrationRun(self, budget, results, runner, rotation).play()

    def knight_incomplete(self):
        """Require a hollow goal marker on the Knight detail page.

        Returns:
            bool: True when the selected Knight shows an uncompleted goal marker.
        """
        return (self.appear(Board.ARBITRATION_TEAM) and self.appear(Board.KNIGHT_CHANGE)
                and self.appear(Board.KNIGHT_UNCLEARED) and not self.appear(Board.KNIGHT_CLEARED))

    def check_knight_clear(self, index, budget):
        """Revisit a zero-star Knight even after the last allowed attempt.

        Args:
            index: One-based Knight number.
            budget: Remaining task time.

        Returns:
            bool: Whether this Knight has a positive clear marker.

        Pages:
            in: board
            out: board
        """
        state = KnightPreparation(self, budget).open_knight(index)
        self.return_to_board(budget)
        if state is KnightState.SKIP:
            raise AbyssTimeout('Cannot verify Knight clear state')
        return state is KnightState.CLEARED

    def prepare_knight(self, index, presets, budget, cleared=(), rotation=None):
        """Prepare the requested Knight and fill any vacant teams before saving.

        Args:
            index: Knight number, starting at one.
            presets: Saved lineup numbers in Knight order.
            cleared: Already completed Knights, including zero-star clears.
            rotation: Run-local record of invalid presets.
            budget: Remaining weekly task time.

        Returns:
            KnightState: Ready to fight, already cleared, or skipped.

        Pages:
            in: board
            out: selected Knight or an unconfirmed editor
        """
        logger.info(f'Prepare Knight {index} with presets {presets}')
        if index in cleared:
            return KnightState.CLEARED
        prep = KnightPreparation(self, budget)
        state = prep.open_knight(index)
        if state is KnightState.SKIP:
            self.handle_leave()
        if state is not KnightState.READY:
            return state
        try:
            prep.open_editor(index)
            if any(not prep.protected.get(node) for node in cleared):
                raise PresetError('Cannot verify a cleared Knight team')
            assignments = prep.fill_teams(index, presets, rotation=rotation)
            prep.save(index, assignments)
            return prep.open_knight(index, detail_only=True)
        except PresetError as error:
            logger.warning(str(error))
            self.handle_leave()
            if isinstance(error, PresetConflict):
                if rotation and error.presets:
                    rotation.reject(error, presets)
                return KnightState.INVALID
            return KnightState.SKIP

    def return_to_board(self, budget):
        """Leave lineup selection without committing an edit.

        Args:
            budget: Deadline for returning to the board.

        Pages:
            in: Knight, King or team editor
            out: board
        """
        logger.info('Return to Anomaly Arbitration board')
        # A failed save may already have clicked Cancel or Back on this frame.
        for _ in budget.frames(self, 20):
            if self.on_home():
                return
            self.handle_leave()

    def fight(self, budget, knight=None, runner=None):
        """Start the selected challenge and refresh the board after the settlement.

        Args:
            budget: Shared deadline for entry, battle and return.
            knight: Expected Knight number, or None for the King.
            runner: Shared AbyssChallenge runner executing combat and settlement.

        Returns:
            ArbitrationProgress | None: Updated board progress, or None if cancelled.

        Pages:
            in: prepared Knight or normal King
            out: board
        """
        logger.info('Start Arbitration challenge')
        self.interval_clear(Board.ARBITRATION_STAGE)
        stage_interval = 4 if knight is None else 2
        cancelled = False
        for _ in budget.frames(self, 45):
            if handle_king_warning(self):
                cancelled = True
                break
            if self.intro_appear() or self.is_in_map_exit() or runner.is_combat_executing():
                break
            if self.appear(POPUP_CANCEL) or self.appear(POPUP_CONFIRM):
                logger.warning('Unexpected confirmation popup while starting Arbitration fight')
                cancelled = True
                break
            if knight is None:
                ready = self.king_normal() and self.king_team_ready() and self.king_effect_ready()
            else:
                ready = knight_detail(self, knight) and self.knight_incomplete()
            if ready:
                self.appear_then_click(Board.ARBITRATION_STAGE, interval=stage_interval)
        if cancelled:
            self.return_to_board(budget)
            return None
        runner.run_challenge(self, budget)
        progress = self.visit(budget)
        return progress if isinstance(progress, ArbitrationProgress) else None

    def read_board(self, knights, budget):
        """Cross-check the Guide against the Knight counter before accepting the board.

        Args:
            knights: Individual Guide counts or None.
            budget: Shared deadline.

        Returns:
            ArbitrationProgress | None: Confirmed counters or conflicting record.

        Pages:
            in: board
            out: board or world
        """
        knight_total = DigitCounter(Board.OCR_KNIGHT_STARS)
        king = DigitCounter(Board.OCR_KING_STARS)
        for image in budget.frames(self, 10):
            if not self.on_home() or not self.appear(self.reward_gift):
                continue
            value, _, total = knight_total.ocr_single_line(image)
            if total != 9:
                continue
            counts = knights if knights is not None else (0, 0, 0)
            if sum(counts) != value:
                logger.warning(f'Knight stars disagree: Guide {knights}, board {value}/{total}')
                self.leave_mode()
                return None
            value, _, total = king.ocr_single_line(image)
            if total == 3 and 0 <= value <= total:
                progress = ArbitrationProgress(counts, value)
                logger.attr(self.storage, progress.display())
                return progress

    def visit(self, budget):
        """Read individual Knights on the Guide and the King counter on the board.

        Args:
            budget: Time left for navigation and reading both records.

        Returns:
            ArbitrationProgress | ActivityStatus: Verified counters, a lock, or an interrupted reading.

        Pages:
            in: page_main
            out: board, or page_main for a locked challenge
        """
        logger.info('Visit Anomaly Arbitration')
        if not self.open_guide():
            raise AbyssTimeout('Treasures Lightward tab unavailable')
        self.interval_clear([Board.ARBITRATION_GO, Board.ARBITRATION_TAB])
        knights = None
        empty_frames = 0
        for image in budget.frames(self, 35):
            if self.on_home() and self.appear(self.reward_gift):
                return self.read_board(knights, budget) or ActivityStatus.INTERRUPTED
            if handle_season_update(self):
                empty_frames = 0
                continue
            if not self.appear(Board.ARBITRATION_TAB):
                empty_frames = 0
                continue
            if self.appear(Board.ARBITRATION_LOCKED):
                logger.info('Anomaly Arbitration is locked')
                self.ui_ensure(page_main)
                return ActivityStatus.LOCKED
            if self.appear(Board.ARBITRATION_GO):
                record = knight_record(image)
                if record is None and Board.KNIGHT_STAR.match_multi_template(image, similarity=KNIGHT_STAR_MATCH):
                    empty_frames = 0
                    continue
                if record is not None:
                    knights = record
                empty_frames = empty_frames + 1 if record is None else 0
                if knights is not None or empty_frames >= GUIDE_EMPTY_FRAMES:
                    click_matched(self, Board.ARBITRATION_GO, interval=3)
                continue
            empty_frames = 0
            click_matched(self, Board.ARBITRATION_TAB)
        return ActivityStatus.INTERRUPTED
