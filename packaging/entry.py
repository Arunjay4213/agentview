"""What `uvx` and `pipx` start. The program keeps its page beside its package, so the wheel carries both in this one folder."""
import os
import sys

def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from agentview.__main__ import main
    sys.exit(main())
