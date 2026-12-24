if __package__:
    from ._internal.interface.check import main
else:
    from _internal.interface.check import main


if __name__ == "__main__":
    raise SystemExit(main())
