"""Run every step in order: python -m seller_pipeline"""
from . import clean, ingest, reconcile, report


def main() -> None:
    for step in (ingest, clean, reconcile, report):
        print(f"\n== {step.__name__.rsplit('.', 1)[-1]}")
        step.main()


if __name__ == "__main__":
    main()
