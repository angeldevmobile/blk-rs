class BlkError(Exception):
    """blk couldn't do what was asked. The message says why, in plain words."""


class BlkNotFound(BlkError):
    """blk isn't installed on this computer: it comes with Blake."""


class NoPro(BlkError):
    """This computer has no Blake Pro license (blk is part of Pro)."""
