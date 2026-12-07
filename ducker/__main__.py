import sys

if "--play-test-sound" in sys.argv:  # short-lived copy that only plays the test sound: skip the UI imports
    from .testsound import FLAG, child_main
    i = sys.argv.index(FLAG)
    sys.exit(child_main(sys.argv[i + 1] if i + 1 < len(sys.argv) else None))

from .app import main

main()
