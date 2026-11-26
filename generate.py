"""Run the approved local V6.1 snow-globe renderer."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / 'engine'))
from render_snow_globe_v61 import main
if __name__ == '__main__':
    main()
