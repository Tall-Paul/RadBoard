"""Board save helper for the KiCad 7 python API.

pcbnew's BOARD.Save() also rewrites the sibling .kicad_pro from the board's
in-memory project, which for a board loaded/created by a standalone script is
the default one - silently dropping the net classes and patterns that
write_project.py put there (and with them the PoE rule in RadBoard.kicad_dru).
save_board() restores the project file after saving.
"""
import os


def save_board(board, path):
    pro = os.path.splitext(path)[0] + ".kicad_pro"
    keep = open(pro, "rb").read() if os.path.exists(pro) else None
    board.Save(path)
    if keep is not None:
        open(pro, "wb").write(keep)
