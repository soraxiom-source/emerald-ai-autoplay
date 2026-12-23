"""Local controller console. One line groups timed key presses under one visible objective."""
import json
import sys
import re
from gamectl import DATA, BUTTONS, capture, command, controller, database, log_step, race, record, summary, time, verify


def sequence(tokens):
    result = []
    for token in tokens:
        match = re.fullmatch(r"([A-Za-z]+)(?::(\d+))?(?:/([0-9.]+))?(?:\*(\d+))?", token)
        if not match:
            raise ValueError(token)
        key, frames, delay, repeats = match.groups()
        frames = int(frames or 10)
        delay = float(delay or 0.85)
        repeats = int(repeats or 1)
        if key not in BUTTONS or not 1 <= frames <= 120 or not 0.1 <= delay <= 10 or not 1 <= repeats <= 64:
            raise ValueError(token)
        result.extend([(key, frames, delay)] * repeats)
    if len(result) > 128:
        raise ValueError('128 inputs maximum')
    return result


def drive(line):
    label, _, buttons = line.partition(' ')
    with controller():
        verify()
        info = summary()
        if not (info['trial'] or info['fresh']):
            raise RuntimeError('研究用セッションを選んでください')
        with database() as db:
            active = race.current(db)
            if active and active[1] != info['boot']:
                raise RuntimeError('別の計測が残っています')
            if label == '計測開始':
                race.start(db, info, time.time())
        steps = sequence(buttons.split())
        if steps:
            record('decision', label)
        for key, frames, delay in steps:
            state = summary()
            if (DATA / 'stop').exists() or state['boot'] != info['boot']:
                raise RuntimeError('停止')
            command('mgba-http.button.hold', key, frames, delay)
            log_step(label, key, frames, delay, state)
        state, token = capture(with_state=True)
        if state['field']:
            grid = state['field'].pop('grid')
            if label == 'map':
                print(*grid, sep='\n')
        print(token, json.dumps(state), flush=True)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        drive(' '.join(sys.argv[1:]))
        sys.exit(0)
    for row in sys.stdin:
        try:
            drive(row.strip())
        except (ValueError, OSError, RuntimeError) as error:
            print(error, flush=True)
        print('READY', flush=True)
