"""Read the current serial state without changing the monitor."""

import argparse

from sony_pvm import PVM1953MD


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="Serial device path")
    args = parser.parse_args()
    with PVM1953MD(args.port) as monitor:
        print(monitor.get_status())
        print(monitor.get_picture_settings())


if __name__ == "__main__":
    main()
