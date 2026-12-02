import cv2
import numpy as np

# Area to search for the door, excludes UI at both sides and the ground
DOOR_SEARCH = (180, 80, 1040, 430)
# Color range of the pink door body in HSV, it is self-luminous so barely affected by map lighting
DOOR_COLOR_LOWER = (142, 80, 135)
DOOR_COLOR_UPPER = (169, 135, 205)


def find_door(image):
    """
    Find the pink door (随意门) to the next domain.
    Use column projection of door-coloured pixels so thin lines crossing the door won't affect.

    Args:
        image (np.ndarray): Screenshot in RGB

    Returns:
        tuple[int, int, int]: (x_center, width, height) on screenshot, or None if not found
    """
    x1, y1, x2, y2 = DOOR_SEARCH
    hsv = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, DOOR_COLOR_LOWER, DOOR_COLOR_UPPER)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    columns = (mask > 0).sum(axis=0)
    peak = int(columns.max())
    if peak < 22:
        return None

    # Expand from peak column, the window on the door splits it into two parts so allow gaps
    valid = columns >= max(10, 0.3 * peak)
    center = int(columns.argmax())
    left = right = center
    gap = 0
    for x in range(center - 1, -1, -1):
        if valid[x]:
            left = x
            gap = 0
        else:
            gap += 1
            if gap > 45:
                break
    gap = 0
    for x in range(center + 1, len(columns)):
        if valid[x]:
            right = x
            gap = 0
        else:
            gap += 1
            if gap > 45:
                break

    width = right - left + 1
    if width < 8 or width > 3.0 * peak + 40:
        return None
    return int((left + right) / 2) + x1, int(width), peak
