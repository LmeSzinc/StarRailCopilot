"""Verify Knight identity and preserve occupied teams while filling vacancies."""
from enum import Enum, auto
from itertools import combinations

from module.base.utils import color_similar, crop, get_color, rgb2luma
from tasks.abyss.assets import assets_abyss_arbitration as Board
from tasks.abyss.assets.assets_abyss_prep import EMPTY_MEMBER, PRESET_SELECTED, PRESET_TAB
from tasks.abyss.preparation import AbyssPreparation, PresetError
from tasks.abyss.presets import preset_matches, shared_member
from tasks.abyss.rotation import PresetConflict
from tasks.abyss.team import TeamLayout, team_matches
from tasks.abyss.ui import click_matched
from tasks.base.assets.assets_base_page import BACK
from tasks.base.assets.assets_base_popup import POPUP_CANCEL, POPUP_CONFIRM

KNIGHT_CARDS = (Board.KNIGHT_ONE, Board.KNIGHT_TWO, Board.KNIGHT_THREE)
KNIGHT_STAR_BANDS = (
    Board.KNIGHT_STAR_BAND_1, Board.KNIGHT_STAR_BAND_2, Board.KNIGHT_STAR_BAND_3,
)
DETAIL_NUMBERS = (Board.KNIGHT_DETAIL_ONE, Board.KNIGHT_DETAIL_TWO, Board.KNIGHT_DETAIL_THREE)
KNIGHT_LAYOUT = TeamLayout(
    Board.KNIGHT_LINEUP, (Board.KNIGHT_LINEUP, Board.KNIGHT_SECOND, Board.KNIGHT_THIRD),
    (Board.KNIGHT_MEMBER_1, Board.KNIGHT_MEMBER_2, Board.KNIGHT_MEMBER_3, Board.KNIGHT_MEMBER_4),
    Board.KNIGHT_FOCUS,
)
# The faintest complete Guide rows still score above this threshold.
KNIGHT_STAR_MATCH = 0.79
SELECTED_GOLD = (255, 215, 134)
# Selected digits contain over 100 gold pixels. Inactive digits have none.
MIN_SELECTED_PIXELS = 60
# Loaded faces have luma deviation above 50. Empty seats are around 25.
MIN_FACE_CONTRAST = 35


class KnightState(Enum):
    CLEARED = auto()
    READY = auto()
    SKIP = auto()
    INVALID = auto()


def knight_result(ui):
    """Recognize three-button or two-button Knight settlement screens.

    Args:
        ui: Current screen controller.

    Returns:
        ButtonWrapper | None: Recognized Knight return action, or None.
    """
    if ui.appear(Board.KNIGHT_OBJECTIVE_MET):
        exits = [button for button in (Board.KNIGHT_EXIT, Board.ARBITRATION_RETURN) if ui.appear(button)]
        return exits[0] if len(exits) == 1 else None
    return None


def knight_record(image):
    """Read complete three-star rows. Unplayed cards have no star outlines.

    Args:
        image: Unlocked Anomaly Arbitration detail panel in the Guide.

    Returns:
        tuple[int, int, int] | None: Stars per Knight, or None when unclear.
    """
    Board.KNIGHT_STAR.clear_offset()
    icons = Board.KNIGHT_STAR.match_multi_template(image, similarity=KNIGHT_STAR_MATCH)
    if not icons:
        return None
    rows = [[], [], []]
    for icon in sorted(icons, key=lambda button: button.area[0]):
        cx = (icon.area[0] + icon.area[2]) // 2
        for row, band in zip(rows, KNIGHT_STAR_BANDS):
            if band.area[0] <= cx <= band.area[2]:
                break
        else:
            return None
        color = get_color(image, icon.area)
        lit = color_similar(color, Board.KNIGHT_STAR.color, threshold=22)
        dark = color_similar(color, Board.KNIGHT_STAR_EMPTY.color, threshold=16)
        if lit == dark or (lit and False in row):
            return None
        row.append(lit)
    if any(len(row) not in (0, 3) for row in rows):
        return None
    return tuple(sum(row) for row in rows)


def knight_detail(ui, index):
    """Check the selected number independently of the stage goal.

    Args:
        ui: Arbitration screen.
        index: One-based Knight number.

    Returns:
        bool: True for a unique gold selection on the requested detail page.
    """
    if not ui.appear(Board.ARBITRATION_TEAM) or not ui.appear(Board.KNIGHT_CHANGE):
        return False
    selected = [number for number, digit in enumerate(DETAIL_NUMBERS, 1)
                if ui.image_color_count(digit, SELECTED_GOLD, count=MIN_SELECTED_PIXELS)]
    return selected == [index] and ui.match_template_luma(DETAIL_NUMBERS[index - 1])


def knight_seats(row, image):
    """Read four empty slots or four loaded faces, rejecting partial lineups.

    Args:
        row: One anchored Knight team.
        image: Editor frame.

    Returns:
        tuple | None: Empty tuple for four vacancies, None for an unknown row.
    """
    if len(row.members) != 4:
        return None
    if all(EMPTY_MEMBER.match_template_luma(crop(image, seat.area, copy=False), direct_match=True)
           for seat in row.members):
        return ()
    faces = row.portraits(image)
    if faces and all(rgb2luma(face).std() >= MIN_FACE_CONTRAST for face in faces):
        return faces
    return None


class KnightEntry:
    """Compare adjacent editor screenshots before protecting any portraits."""

    def __init__(self):
        self.areas = self.seats = None

    def observe(self, ui, rows, image):
        """Accept a stationary editor with the same occupants in all three rows.

        Args:
            ui: Arbitration screen.
            rows: Rows anchored on this screenshot.
            image: Current editor screenshot.

        Returns:
            dict | None: Verified seats by row, or None while the editor is moving.
        """
        previous, saved = self.areas, self.seats
        self.areas = self.seats = None
        if ([row.index for row in rows] != [1, 2, 3] or sum(row.focused for row in rows) != 1
                or not (ui.appear(PRESET_TAB) or ui.appear(PRESET_SELECTED))):
            return None
        seats = {row.index: knight_seats(row, image) for row in rows}
        if any(faces is None for faces in seats.values()):
            raise PresetError('Cannot verify Knight lineups')
        self.areas = [row.badge.area for row in rows]
        self.seats = seats
        if self.areas != previous:
            return None
        for row in rows:
            old = saved[row.index]
            if bool(old) != bool(seats[row.index]) or (old and not team_matches(old, row, image)):
                return None
        return seats


class KnightPreparation(AbyssPreparation):
    drawer_open_on_entry = True
    saved_target = None
    preserve_target = False
    protected = None
    target = None
    focused = None

    def open_knight(self, index, detail_only=False):
        """Open a numbered card without changing any lineup.

        Args:
            index: One-based Knight number.
            detail_only: Reject an editor after saving the teams.

        Returns:
            KnightState: Clear, editable, or unknown.

        Pages:
            in: board or saved Knight detail
            out: Knight detail or three-row editor
        """
        card = self.ui.cards[index - 1]
        self.ui.interval_clear(card)
        for _ in self.budget.frames(self.ui, 20):
            if self.ui.appear(POPUP_CANCEL) or self.ui.appear(POPUP_CONFIRM):
                return KnightState.SKIP
            if self.ui.team_rows():
                return KnightState.SKIP if detail_only else KnightState.READY
            if knight_detail(self.ui, index):
                if self.ui.appear(Board.KNIGHT_CLEARED):
                    return KnightState.CLEARED
                if self.ui.knight_incomplete():
                    return KnightState.READY
            if self.ui.appear(Board.KNIGHT_CHANGE):
                return KnightState.SKIP
            if self.ui.on_home():
                self.ui.appear_then_click(card, interval=2)

    def check_popup(self):
        """Refuse unsolicited confirmation before inspecting any background controls."""
        if self.ui.appear(POPUP_CANCEL) or self.ui.appear(POPUP_CONFIRM):
            raise PresetError('Unexpected Knight confirmation')

    def editor_rows(self):
        """Check all saved rows before every editor action.

        Returns:
            list: Positively recognized editor rows, or an empty list during entry.

        Raises:
            PresetError: A protected lineup changed or a confirmation appeared.
        """
        self.check_popup()
        rows = self.ui.team_rows()
        if self.protected is None:
            return rows
        if not rows:
            if self.ui.appear(Board.KNIGHT_CHANGE) or self.ui.on_home():
                raise PresetError('Left the editor before verifying Knight teams')
            return []
        if [row.index for row in rows] != [1, 2, 3] or sum(row.focused for row in rows) != 1:
            raise PresetError('Ambiguous Knight editor')
        if self.target and rows[self.target - 1].focused:
            self.focused = self.target
        if self.focused and not rows[self.focused - 1].focused:
            raise PresetError('Knight focus changed')
        image = self.ui.device.image
        for row in rows:
            faces = knight_seats(row, image)
            saved = self.protected.get(row.index)
            if saved == () and faces != ():
                raise PresetError(f'Knight {row.index} is no longer empty')
            if faces is None or (saved and not team_matches(saved, row, image)):
                raise PresetError(f'Knight {row.index} changed or is incomplete')
        return rows

    def open_editor(self, index):
        """Snapshot all three rows before opening the preset drawer.

        Args:
            index: One-based target row.

        Pages:
            in: Knight detail or editor
            out: verified three-row editor
        """
        from_detail = knight_detail(self.ui, index)
        entry = KnightEntry()
        self.ui.interval_clear(Board.KNIGHT_CHANGE)
        for image in self.budget.frames(self.ui, 20):
            rows = self.editor_rows()
            saved = entry.observe(self.ui, rows, image)
            if saved is not None:
                # Keep even the vacancies unchanged until their own turn.
                target = saved.pop(index)
                self.preserve_target = bool(target and not from_detail)
                self.saved_target = target if from_detail else None
                self.protected = saved
                return
            if not rows and knight_detail(self.ui, index) and self.ui.knight_incomplete():
                click_matched(self.ui, Board.KNIGHT_CHANGE)

    def focus(self, node):
        """Keep the selected row fixed once the drawer opens.

        Args:
            node: One-based Knight number.

        Pages:
            in: team editor
            out: preset list with this node focused
        """
        self.target = node
        self.focused = None
        super().focus(node)

    def fill_teams(self, index, presets, rotation=None):
        """Apply distinct presets to the target and vacant rows only.

        Args:
            index: Knight to challenge.
            presets: Three preset numbers in Knight order.
            rotation: Conflicts confirmed earlier in this run.

        Returns:
            dict: Preset portraits keyed by the assigned Knight number.

        Pages:
            in: verified three-row editor
            out: filled editor focused on the requested Knight
        """
        pending = [index] + [number for number, faces in self.protected.items() if not faces]
        if len(presets) != 3 or any(not 1 <= presets[node - 1] <= 12 for node in pending):
            raise PresetConflict('Missing or invalid Knight preset')
        if len({presets[node - 1] for node in pending}) != len(pending):
            raise PresetConflict('Repeated Knight preset')
        if rotation and not rotation.allows({presets[node - 1] for node in pending}):
            raise PresetConflict('Known conflict between editable Knight teams')

        assignments = {}
        for node in pending:
            self.focus(node)
            self.protected.pop(node, None)
            assignment = self.assign(node, presets[node - 1], [], protected=self.protected.values(),
                                     read_only=self.preserve_target and node == index)
            if not preset_matches(assignment.preset, assignment.seats):
                raise PresetError(f'Knight {node} does not match the preset')
            self.protected[node] = assignment.seats
            assignments[node] = assignment.preset
        if self.focused != index:
            self.focus(index)
        return assignments

    def save(self, index, assignments):
        """Submit three verified teams once and wait for a positive landing.

        Args:
            index: One-based target row.
            assignments: Preset portraits keyed by Knight number.

        Pages:
            in: filled Knight editor
            out: matching Knight detail or board
        """
        self.ui.interval_clear([Board.ARBITRATION_STAGE, BACK])
        submitted = None
        for image in self.budget.frames(self.ui, 24):
            if submitted:
                self.check_popup()
                if self.ui.on_home() or knight_detail(self.ui, index):
                    return
                if self.ui.team_rows() and self.ui.appear(submitted, interval=2):
                    raise PresetError('Knight lineup submission rejected')
                continue
            rows = self.editor_rows()
            if not rows:
                continue
            teams = {row.index: knight_seats(row, image) for row in rows}
            if (not rows[index - 1].focused or index not in assignments or self.protected.keys() != teams.keys()
                    or not all(teams.values())):
                raise PresetError('Incomplete Knight lineups')
            if any(not preset_matches(preset, teams[node]) for node, preset in assignments.items()):
                raise PresetError('Knight lineups do not match the presets')
            if any(shared_member(a, b) for a, b in combinations(teams.values(), 2)):
                raise PresetError('Repeated Knight character')
            # Back is safe only for a saved lineup that still matches every seat.
            unchanged = (self.saved_target and len(assignments) == 1
                         and team_matches(self.saved_target, rows[index - 1], image))
            if self.ui.match_template_color(Board.ARBITRATION_STAGE):
                action = Board.ARBITRATION_STAGE
            elif unchanged and self.ui.appear(BACK):
                action = BACK
            else:
                continue
            if click_matched(self.ui, action):
                submitted = action
