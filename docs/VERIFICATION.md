# Verification

Run `python -B -m unittest discover -s tests` from a fresh checkout. The requirements file covers local validation, synthetic clocks, fixture media checks and mocked YouTube behavior. An external Lemo runtime, pinned skill checkout and historical documentary inputs enable additional tests and are not part of the source distribution.

The sample clips in the historical benchmark were development runs with local renderer dependencies and Windows owners' review. The README reports the recorded preview timing, memory and resume measurements. The portable smoke commands verify the schemas and synthetic shot timing for the examples. Those commands perform no real narration synthesis, account actions or full production render.

The clean Windows checkout passed 214 tests and reported 59 skips with Python 3.11.9, Node 26.12.1, and FFmpeg 9.1. A separate run with the reviewed optional YouTube skill checkout passed all nine router tests. Both synthetic documentary examples compiled two shots with a 14.08-second timeline.
