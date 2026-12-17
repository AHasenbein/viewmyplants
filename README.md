# View my plants

A live camera on my plants: https://ahasenbein.github.io/viewmyplants/

- `index.html` is the page, hosted on GitHub Pages. It loads a new picture up to 4 times a second and shows the laptop's battery.
- `server/plantcam.py` runs on a Windows laptop. It reads the webcam and serves the newest picture at `http://127.0.0.1:8090/frame.jpg`.
- [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) gives that port a public HTTPS address.

## Running the server

```
pip install opencv-python-headless
python server/plantcam.py
tailscale funnel --bg 8090
```

Then set `FRAME` in `index.html` to your Funnel address and `ORIGIN` in `plantcam.py` to your page's address. To keep it running, start the script from a Windows scheduled task that runs at logon and repeats every 2 minutes; extra copies exit because the port is taken.
