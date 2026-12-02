import argparse

from scripts.seed.base_seed import run as run_base
from scripts.seed.dev_seed import run as run_dev
from scripts.seed.test_seed import run as run_test


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--environment', choices=['base', 'development', 'test'], default='base')
    args = parser.parse_args()

    if args.environment == 'base':
        run_base()
    elif args.environment == 'development':
        run_dev()
    else:
        run_test()


if __name__ == '__main__':
    main()
