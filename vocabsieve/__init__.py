# Make stdout/stderr tolerate Finnish characters: on Windows the default stream
# encoding (cp125x) raises UnicodeEncodeError when VocabSieve prints ä/ö text
# (e.g. a "word not found" message during a dictionary miss), which pops an error
# dialog. Reconfigure to UTF-8 with replacement so no print can crash. Guarded —
# stdout may be None under pythonw.
import os as _os
import sys as _sys
for _name in ("stdout", "stderr"):
    _stream = getattr(_sys, _name)
    if _stream is None:
        # pythonw.exe (no console) sets stdout/stderr to None → any print() would
        # crash. Give them a UTF-8 sink so VocabSieve's prints are harmlessly dropped.
        try:
            setattr(_sys, _name, open(_os.devnull, "w", encoding="utf-8", errors="replace"))
        except Exception:
            pass
    else:
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

import importlib.metadata
__version__ = importlib.metadata.version('vocabsieve')
