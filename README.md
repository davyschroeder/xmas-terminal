# xmas-terminal

A Christmas scene in your Linux terminal: a tree with blinking lights and a shining
star, presents underneath, snow that falls and piles up on the ground, Santa's
sleigh flying past now and then, and a countdown to Christmas. After Christmas it
counts down to New Year, with fireworks at midnight.

It speaks Dutch when your system language is Dutch and English otherwise.

## Run it

Only Python 3 is needed (it uses `curses`, which comes with Python on Linux and macOS).

```bash
curl -fsSLO https://github.com/davyschroeder/xmas-terminal/raw/main/xmas.py
python3 xmas.py
```

Use `python3 xmas.py --nl` or `--en` to pick the language yourself.

## Keys

| Key | What it does |
| --- | --- |
| `l` or space | another way of lighting the tree: twinkling, chasing, steady or rainbow |
| `+` / `-` | more or less snow |
| `s` | send Santa past right now |
| `f` | fireworks |
| `q` | quit |

The window should be at least 30 × 14 characters; the tree grows with a bigger window.

## License

MIT, see [LICENSE](LICENSE).
