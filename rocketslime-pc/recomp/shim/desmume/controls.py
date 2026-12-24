class Keys:
    KEY_NONE = 0
    KEY_A, KEY_B, KEY_SELECT, KEY_START, KEY_RIGHT, KEY_LEFT, KEY_UP, KEY_DOWN, KEY_R, KEY_L, KEY_X, KEY_Y = range(1, 13)


def keymask(k): return 1 << (k - 1) if k > 0 else 0
