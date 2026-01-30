"""Entry point for the trader application."""

import sys

from apps.trader.healthcheck import main as healthcheck_main


def main() -> None:
    """Main entry point - dispatch to subcommands."""
    if len(sys.argv) > 1:
        command = sys.argv[1]
        if command == "healthcheck":
            healthcheck_main()
        elif command == "run":
            # Import here to avoid circular imports
            from apps.trader.runner import main as runner_main

            runner_main()
        else:
            print(f"Unknown command: {command}")
            print("Usage: python -m apps.trader [healthcheck|run]")
            sys.exit(1)
    else:
        # Default: run healthcheck
        healthcheck_main()


if __name__ == "__main__":
    main()
