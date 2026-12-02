import multiprocessing

from sesh_clipper.app import SeshClipperApp


def main() -> None:
    multiprocessing.freeze_support()
    app = SeshClipperApp()
    app.run()


if __name__ == "__main__":
    main()
