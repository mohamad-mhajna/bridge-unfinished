"""
Console version (no island), handy for testing and debugging.

    python main.py             turn on now, print what it hears and says. Ctrl+C to stop
    python main.py --devices   list audio devices
"""
import sys
import time

from interpreter import Interpreter


def list_devices():
    import sounddevice as sd
    for i, d in enumerate(sd.query_devices()):
        if d["hostapi"] != 0:
            continue
        kinds = [k for k, n in (("in", d["max_input_channels"]), ("out", d["max_output_channels"])) if n]
        print(f"{i:3}  [{'/'.join(kinds):6}]  {d['name']}")


def main():
    if "--devices" in sys.argv:
        list_devices()
        return
    interp = Interpreter()
    interp.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        interp.stop()


if __name__ == "__main__":
    main()
