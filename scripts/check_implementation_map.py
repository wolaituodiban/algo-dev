if __package__:
    from ._internal.implementation.check import main
else:
    from _internal.implementation.check import main


if __name__ == "__main__":
    raise SystemExit(main())
