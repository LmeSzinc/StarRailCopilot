from dataclasses import dataclass

import cv2
import numpy as np

from tasks.map.minimap.radar import Radar


@dataclass(frozen=True)
class EnemyMarker:
    bearing: float
    distance: float


class AbyssRadar(Radar):
    # Thresholds measured on ARENA_SPAWN_FRAME.png and PURE_FICTION_ARENA.png.
    RED_HUE_RANGES = ((0, 8), (171, 179))
    CORE_SATURATION_BRIGHTNESS = ((150, 145), (95, 130))
    CORE_WIDTH = (3, 15)
    CORE_HEIGHT = (3, 12)
    CORE_PIXELS = (7, 100)
    CIRCLE_EDGE = 4
    PLAYER_RED_SATURATION = 65
    PLAYER_RED_BRIGHTNESS = 100
    PLAYER_CYAN_HUE = (85, 105)
    PLAYER_CYAN_SATURATION = 110
    PLAYER_CYAN_BRIGHTNESS = 100
    PLAYER_CYAN_PIXELS = 12
    PLAYER_RED_PIXELS = 5

    def enemy(self, image):
        """Read an isolated red enemy marker inside the arena minimap.

        Args:
            image: Current arena screenshot.

        Returns:
            EnemyMarker | None: Single detected marker, or None if ambiguous/absent.
        """
        radius = self.MINIMAP_RADIUS
        minimap = self.get_minimap(image, radius)
        hsv = cv2.cvtColor(minimap, cv2.COLOR_RGB2HSV)
        for saturation, brightness in self.CORE_SATURATION_BRIGHTNESS:
            markers = self._markers(hsv, radius, saturation, brightness)
            if markers:
                return markers[0] if len(markers) == 1 else None
        return None

    def _markers(self, hsv, radius, saturation, brightness):
        """Locate a red core before considering its translucent halo."""
        mask = self._red_mask(hsv, saturation, brightness)
        mask = cv2.bitwise_and(mask, self.get_circle_mask(hsv))
        _, _, components, centers = cv2.connectedComponentsWithStats(mask)
        found = []
        min_width, max_width = self.CORE_WIDTH
        min_height, max_height = self.CORE_HEIGHT
        min_pixels, max_pixels = self.CORE_PIXELS
        for (_, _, width, height, pixels), center in zip(components[1:], centers[1:]):
            if not (min_width <= width <= max_width and min_height <= height <= max_height
                    and min_pixels <= pixels <= max_pixels):
                continue
            offset = center - radius
            distance = float(np.linalg.norm(offset))
            if distance < radius - self.CIRCLE_EDGE:
                found.append(EnemyMarker(self.position2direction(offset), distance))
        return found

    @staticmethod
    def _hue_mask(hsv, hues, saturation, brightness):
        """Match a hue interval with lower bounds on saturation and brightness."""
        low, high = hues
        maximum = np.iinfo(hsv.dtype).max
        return cv2.inRange(hsv, (low, saturation, brightness), (high, maximum, maximum))

    def _red_mask(self, hsv, saturation, brightness):
        """Build the red hue mask for both sides of OpenCV's hue wheel."""
        return cv2.bitwise_or(*(self._hue_mask(hsv, hues, saturation, brightness) for hues in self.RED_HUE_RANGES))

    def overlaps_player(self, image):
        """Identify red pixels immediately beside the player's cyan minimap arrow.

        Args:
            image: Current arena screenshot.

        Returns:
            bool: True when an enemy marker overlaps the player arrow.
        """
        patch = self.get_minimap(image, self.DIRECTION_RADIUS)
        hsv = cv2.cvtColor(patch, cv2.COLOR_RGB2HSV)
        red = self._red_mask(hsv, self.PLAYER_RED_SATURATION, self.PLAYER_RED_BRIGHTNESS)
        cyan = self._hue_mask(hsv, self.PLAYER_CYAN_HUE, self.PLAYER_CYAN_SATURATION, self.PLAYER_CYAN_BRIGHTNESS)
        # On the overlapping frame both flanks remain red and the center arrow is cyan.
        center = self.DIRECTION_RADIUS
        return (cv2.countNonZero(cyan) >= self.PLAYER_CYAN_PIXELS
                and cv2.countNonZero(red[:, :center]) >= self.PLAYER_RED_PIXELS
                and cv2.countNonZero(red[:, center:]) >= self.PLAYER_RED_PIXELS)
