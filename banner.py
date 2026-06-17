"""ZepheniaLabs emblem - terminal banner (braille art + lavender->indigo gradient)."""

ART_LINES = [
    '                       ⣰⣆',
    '                     ⢀⣼⣿⣿⣧',
    '                     ⠾⠿⢣⡌⠻⠷  ⢀⣴⣄⡀',
    '             ⢰⣿⣿⣿⣿⣶⣶⣶⣶⣶⣤⣤⡀  ⣠⣿⣿⢟⣴⣦⡄',
    '             ⣰⣦⣭⣭⣭⣭⣛⣛⣛⣛⡿⠿⠿⢄⣾⣿⡿⣡⣾⣿⠟⠁',
    '             ⠛⠛⠛⠻⠿⠿⢿⠿⣿⣿⣷⡀⣴⣿⣿⢏⣼⣿⡿⠋',
    '                  ⢠⣾⣆ ⣴⣧⠾⠿⠟⣵⣿⣿⠟⠁',
    '              ⢠⣿⡦ ⠸⣿⣿⣎⢿⣿⣆⣠⣾⣿⡿⠃ ⢴⣿⡄',
    '             ⣰⣿⡟⢳⠆ ⠹⣿⣿⡜⣿⣿⣆    ⠰⡞⢻⣿⣆',
    '            ⠰⠿⠿⠿⠿⠿⠷ ⠹⣿⣿⡜⣿⣿⡆  ⠾⠿⠿⠿⠿⠿⠆',
    '                     ⢻⣿⣷⡘⣿⣿⡄',
    '                      ⠻⠿⠗⠘⠉',
]

ROW_COLORS = [189, 188, 182, 182, 146, 146, 139, 139, 103, 103, 103, 96]

def render(color=True):
    """Return the emblem banner; colored (xterm-256) or plain."""
    if not color:
        return "\n".join(ART_LINES)
    return "\n".join(f"\033[38;5;{c}m{L}\033[0m" for L, c in zip(ART_LINES, ROW_COLORS))
