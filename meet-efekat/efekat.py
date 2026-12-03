"""
Gest efekat za Google Meet (preko OBS Virtual Camera).

Kamera -> MediaPipe prati ruku -> gde predjes rukom, ti postajes "anime" (ili drugi stil)
-> slika ide u virtuelnu kameru koju biras u Meetu.

Gestovi:
  otvoren dlan (pomeras)  -> "brises" i otkrivas efekat tamo gde je presao dlan
  kaziprst (samo on gore) -> precizna cetkica (vrh prsta)
  V znak (drzi ~1s)       -> ceo kadar prelazi u efekat (potpuna zamena) / vraca nazad
  pesnica (drzi ~1s)      -> brise efekat, vraca te u normalu
  palac gore (drzi ~1s)   -> sledeci stil

Tasteri u prozoru za pregled:
  q izlaz | s sledeci stil | c obrisi | f ceo kadar | h HUD | m ogledalo
"""

import argparse
import glob
import math
import os
import threading
import time
import urllib.request

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
HAND_MODEL = os.path.join(MODELS, "hand_landmarker.task")
HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)
SEG_MODEL = os.path.join(MODELS, "selfie_segmenter_landscape.tflite")
SEG_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/image_segmenter/"
    "selfie_segmenter_landscape/float16/latest/selfie_segmenter_landscape.tflite"
)


# ----------------------------------------------------------------------------
# Stilovi (efekti)
# ----------------------------------------------------------------------------

def style_cartoon(bgr):
    """Brzi "anime/crtani" izgled bez AI modela: glatke boje + tamne konture."""
    h, w = bgr.shape[:2]
    small = cv2.resize(bgr, (w // 2, h // 2))
    for _ in range(2):
        small = cv2.bilateralFilter(small, 9, 60, 60)
    # posterizacija boja
    small = (small // 24) * 24 + 12
    # malo jace boje
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * 1.35, 0, 255)
    hsv[..., 2] = np.clip(hsv[..., 2] * 1.08, 0, 255)
    small = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    color = cv2.resize(small, (w, h))
    gray = cv2.medianBlur(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), 7)
    edges = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 9, 4
    )
    return cv2.bitwise_and(color, color, mask=edges)


def style_sketch(bgr):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    inv = 255 - gray
    blur = cv2.GaussianBlur(inv, (21, 21), 0)
    sketch = cv2.divide(gray, 255 - blur, scale=256)
    return cv2.cvtColor(sketch, cv2.COLOR_GRAY2BGR)


def style_thermal(bgr):
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    return cv2.applyColorMap(gray, cv2.COLORMAP_INFERNO)


def style_hologram(bgr):
    h, w = bgr.shape[:2]
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    out = np.zeros_like(bgr, dtype=np.float32)
    out[..., 0] = g * 255  # plava
    out[..., 1] = g * 220  # zelena
    out[..., 2] = g * 60
    lines = (np.arange(h) % 4 < 2).astype(np.float32)[:, None, None]
    out *= 0.65 + 0.35 * lines
    shift = int(4 + 3 * math.sin(time.time() * 7))
    out[..., 2] = np.roll(out[..., 2], shift, axis=1)
    return np.clip(out, 0, 255).astype(np.uint8)


class AnimeGAN:
    """AnimeGAN (v2/v3) ONNX model: pravi anime izgled. Treba .onnx fajl u models/."""

    def __init__(self, path, long_side=512):
        import onnxruntime as ort

        avail = ort.get_available_providers()
        pref = [
            "CUDAExecutionProvider",
            "DmlExecutionProvider",  # Windows, bilo koja graficka
            "CoreMLExecutionProvider",  # Mac
            "CPUExecutionProvider",
        ]
        providers = [p for p in pref if p in avail]
        self.sess = ort.InferenceSession(path, providers=providers)
        inp = self.sess.get_inputs()[0]
        self.name = inp.name
        shape = inp.shape
        self.nchw = len(shape) == 4 and shape[1] == 3
        hw = shape[2:4] if self.nchw else shape[1:3]
        self.fixed = all(isinstance(d, int) and d > 0 for d in hw)
        self.fixed_hw = tuple(hw) if self.fixed else None
        self.long_side = long_side
        self.label = "anime AI (" + os.path.basename(path) + ", " + providers[0] + ")"

    def __call__(self, bgr):
        h, w = bgr.shape[:2]
        if self.fixed:
            th, tw = self.fixed_hw
        else:
            s = self.long_side / max(h, w)
            th = max(32, int(round(h * s / 32)) * 32)
            tw = max(32, int(round(w * s / 32)) * 32)
        img = cv2.cvtColor(cv2.resize(bgr, (tw, th)), cv2.COLOR_BGR2RGB)
        x = img.astype(np.float32) / 127.5 - 1.0
        x = x.transpose(2, 0, 1)[None] if self.nchw else x[None]
        out = self.sess.run(None, {self.name: x})[0][0]
        if self.nchw:
            out = out.transpose(1, 2, 0)
        out = ((out + 1.0) * 127.5).clip(0, 255).astype(np.uint8)
        return cv2.resize(cv2.cvtColor(out, cv2.COLOR_RGB2BGR), (w, h))


def build_styles(anime_size):
    styles = []
    for path in sorted(glob.glob(os.path.join(MODELS, "*.onnx"))):
        try:
            model = AnimeGAN(path, anime_size)
            model(np.zeros((240, 320, 3), np.uint8))  # probni prolaz
            styles.append((model.label, model))
            print("[ok] AI model ucitan:", model.label)
        except Exception as e:  # noqa: BLE001
            print("[!] Ne mogu da ucitam", path, "->", e)
    styles += [
        ("crtani (bez AI)", style_cartoon),
        ("skica", style_sketch),
        ("termovizija", style_thermal),
        ("hologram", style_hologram),
    ]
    return styles


class AsyncStylizer:
    """Racuna stil u pozadini da kamera ostane glatka i kad je AI spor."""

    def __init__(self, styles):
        self.styles = styles
        self.idx = 0
        self._frame = None
        self._result = None
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._stop = False
        self.ms = 0.0
        threading.Thread(target=self._loop, daemon=True).start()

    @property
    def name(self):
        return self.styles[self.idx][0]

    def next(self):
        self.idx = (self.idx + 1) % len(self.styles)
        with self._lock:
            self._result = None

    def submit(self, frame):
        with self._lock:
            self._frame = frame
        self._event.set()

    def result(self):
        with self._lock:
            return self._result

    def stop(self):
        self._stop = True
        self._event.set()

    def _loop(self):
        while not self._stop:
            self._event.wait()
            self._event.clear()
            with self._lock:
                frame, idx = self._frame, self.idx
            if frame is None:
                continue
            t = time.time()
            try:
                out = self.styles[idx][1](frame)
            except Exception as e:  # noqa: BLE001
                print("[!] greska u stilu:", e)
                out = style_cartoon(frame)
            self.ms = (time.time() - t) * 1000
            with self._lock:
                if idx == self.idx:
                    self._result = out


# ----------------------------------------------------------------------------
# Ruka i gestovi
# ----------------------------------------------------------------------------

def ensure_model(path, url, what):
    if os.path.exists(path):
        return
    os.makedirs(MODELS, exist_ok=True)
    print("Preuzimam model za %s (samo prvi put)..." % what)
    urllib.request.urlretrieve(url, path)


class PersonSegmenter:
    """Pravi masku osobe (1 = ti, 0 = pozadina), da efekat ide samo na tebe."""

    def __init__(self):
        from mediapipe.tasks.python import BaseOptions, vision

        ensure_model(SEG_MODEL, SEG_MODEL_URL, "izdvajanje osobe")
        opts = vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=SEG_MODEL),
            running_mode=vision.RunningMode.VIDEO,
            output_confidence_masks=True,
            output_category_mask=False,
        )
        self.seg = vision.ImageSegmenter.create_from_options(opts)
        self.t0 = time.time()
        self.prev = None

    def mask(self, bgr, out_size):
        """Vraca masku osobe velicine out_size (w, h), float32 0..1, izglacanu kroz vreme."""
        import mediapipe as mp

        small = cv2.resize(bgr, (256, 144))  # model ionako radi na 256x144
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        ts = int((time.time() - self.t0) * 1000)
        res = self.seg.segment_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
        m = res.confidence_masks[0].numpy_view()[..., 0].astype(np.float32)
        m = cv2.resize(m, out_size)
        # ostrije ivice (model daje mekan prelaz) + smirivanje treperenja izmedju kadrova
        m = np.clip((m - 0.35) / 0.3, 0, 1)
        if self.prev is not None and self.prev.shape == m.shape:
            m = 0.6 * m + 0.4 * self.prev
        self.prev = m
        return m

    def close(self):
        self.seg.close()


class HandTracker:
    def __init__(self):
        from mediapipe.tasks.python import BaseOptions, vision

        ensure_model(HAND_MODEL, HAND_MODEL_URL, "ruku")
        opts = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=HAND_MODEL),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.lm = vision.HandLandmarker.create_from_options(opts)
        self.t0 = time.time()

    def detect(self, bgr):
        import mediapipe as mp

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts = int((time.time() - self.t0) * 1000)
        res = self.lm.detect_for_video(image, ts)
        h, w = bgr.shape[:2]
        return [
            np.array([[p.x * w, p.y * h] for p in hand], np.float32)
            for hand in (res.hand_landmarks or [])
        ]


def classify(pts):
    """Vraca (gest, velicina_sake). pts = 21 tacaka MediaPipe ruke u pikselima."""
    wrist = pts[0]
    size = float(np.linalg.norm(pts[9] - wrist)) + 1e-6

    def extended(tip, pip):
        return bool(np.linalg.norm(pts[tip] - wrist) > np.linalg.norm(pts[pip] - wrist) * 1.12)

    idx, mid, ring, pinky = (
        extended(8, 6),
        extended(12, 10),
        extended(16, 14),
        extended(20, 18),
    )
    thumb_out = bool(np.linalg.norm(pts[4] - pts[17]) > size * 1.1)
    thumb_up = bool(
        thumb_out and pts[4][1] < pts[3][1] < pts[2][1] and pts[4][1] < pts[5][1] - size * 0.4
    )

    n = idx + mid + ring + pinky
    if n >= 4:
        return "dlan", size
    if idx and mid and not ring and not pinky:
        return "V", size
    if idx and not mid and not ring and not pinky:
        return "prst", size
    if n == 0 and thumb_up:
        return "palac", size
    if n == 0:
        return "pesnica", size
    return "nista", size


class HoldDetector:
    """Gest mora da se drzi neko vreme da bi se aktivirao (da ne okida slucajno)."""

    def __init__(self, hold=0.8, cooldown=1.0):
        self.hold, self.cooldown = hold, cooldown
        self.current, self.since, self.last_fire = None, 0.0, 0.0

    def update(self, gesture, now):
        if gesture != self.current:
            self.current, self.since = gesture, now
        progress = min(1.0, (now - self.since) / self.hold)
        if progress >= 1.0 and now - self.last_fire > self.cooldown:
            self.last_fire = now
            self.since = now + 99  # ne okidaj ponovo dok se gest ne promeni
            return gesture, 1.0
        return None, progress if now >= self.since else 0.0


# ----------------------------------------------------------------------------
# Glavna petlja
# ----------------------------------------------------------------------------

def open_virtual_cam(w, h, fps, enabled):
    if not enabled:
        return None
    try:
        import pyvirtualcam

        cam = pyvirtualcam.Camera(width=w, height=h, fps=fps, fmt=pyvirtualcam.PixelFormat.BGR)
        print("[ok] Virtuelna kamera:", cam.device, "-> izaberi je u Google Meetu")
        return cam
    except Exception as e:  # noqa: BLE001
        print("[!] Virtuelna kamera nije dostupna:", e)
        print("    Instaliraj OBS Studio i jednom klikni 'Start Virtual Camera', pa ga ugasi.")
        return None


def main():
    ap = argparse.ArgumentParser(description="Gest efekat za Google Meet")
    ap.add_argument("--camera", type=int, default=0, help="indeks prave kamere (0, 1, ...)")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--anime-size", type=int, default=512, help="rezolucija za AI (manje = brze)")
    ap.add_argument("--no-virtual", action="store_true", help="samo pregled, bez virtuelne kamere")
    ap.add_argument("--no-preview", action="store_true", help="bez prozora za pregled")
    ap.add_argument(
        "--ceo-kadar",
        action="store_true",
        help="efekat ide i na pozadinu (podrazumevano je samo na tebi)",
    )
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.camera)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)
    ok, frame = cap.read()
    if not ok:
        raise SystemExit("Ne mogu da otvorim kameru. Probaj --camera 1")
    h, w = frame.shape[:2]

    styles = build_styles(args.anime_size)
    stylizer = AsyncStylizer(styles)
    tracker = HandTracker()
    segmenter = PersonSegmenter()
    only_me = not args.ceo_kadar
    vcam = open_virtual_cam(w, h, args.fps, not args.no_virtual)

    mask = np.zeros((h, w), np.float32)  # 0 = ti, 1 = efekat
    prev_brush = {}  # poslednja pozicija cetkice po ruci
    hold = HoldDetector()
    full_anim = None  # (start_time, center, direction) animacija ceo-kadar
    show_hud, mirror = True, True
    fps_t, fps_n, fps = time.time(), 0, 0.0
    diag = math.hypot(w, h)

    print("Radi. Tasteri: q izlaz | s stil | c obrisi | f ceo kadar | p samo ja/sve | h HUD | m ogledalo")
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if mirror:
            frame = cv2.flip(frame, 1)
        now = time.time()
        stylizer.submit(frame)

        hands = tracker.detect(frame)
        gestures = []
        seen = set()
        for i, pts in enumerate(hands):
            g, size = classify(pts)
            gestures.append((g, pts, size))
            if g in ("dlan", "prst"):
                if g == "dlan":
                    pos = (pts[0] + pts[9]) / 2  # centar dlana
                    radius = int(size * 1.15)
                else:
                    pos = pts[8]
                    radius = int(max(18, size * 0.35))
                p = (int(pos[0]), int(pos[1]))
                q = prev_brush.get(i, p)
                cv2.line(mask, q, p, 1.0, thickness=radius * 2, lineType=cv2.LINE_AA)
                cv2.circle(mask, p, radius, 1.0, -1, cv2.LINE_AA)
                prev_brush[i] = p
                seen.add(i)
        for i in list(prev_brush):
            if i not in seen:
                del prev_brush[i]

        # gestovi koji se drze (prva ruka koja nije cetkica)
        main_g = next((g for g in gestures if g[0] in ("V", "pesnica", "palac")), None)
        fired, progress = hold.update(main_g[0] if main_g else None, now)
        if fired == "V":
            center = tuple(int(v) for v in main_g[1][9])
            going_full = mask.mean() < 0.95
            full_anim = (now, center, 1 if going_full else -1)
        elif fired == "pesnica":
            center = tuple(int(v) for v in main_g[1][9])
            full_anim = (now, center, -1)
        elif fired == "palac":
            stylizer.next()
            print("Stil:", stylizer.name)

        # animacija: krug koji se siri (u efekat) ili skuplja (nazad u tebe)
        if full_anim:
            t0, c, d = full_anim
            k = min(1.0, (now - t0) / 0.7)
            ease = 1 - (1 - k) ** 3
            circle = np.zeros_like(mask)
            if d > 0:
                cv2.circle(circle, c, int(ease * diag), 1.0, -1, cv2.LINE_AA)
                mask = np.maximum(mask, circle)
            else:
                cv2.circle(circle, c, int((1 - ease) * diag), 1.0, -1, cv2.LINE_AA)
                mask = np.minimum(mask, circle)
            if k >= 1.0:
                full_anim = None
                mask[:] = 1.0 if d > 0 else 0.0

        # spajanje: ti + efekat preko maske, sa mekom ivicom i sjajem na granici
        styled = stylizer.result()
        out = frame
        if styled is not None and mask.min() >= 1.0 and not only_me:
            out = styled
        elif styled is not None and mask.max() > 0:
            # racunamo na 1/4 rezolucije pa uvecavamo: mnogo brze, a ivica je ionako meka
            small = cv2.resize(mask, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
            soft_s = cv2.GaussianBlur(small, (0, 0), 2.5)
            edge_s = cv2.GaussianBlur(np.abs(soft_s - small), (0, 0), 1.2)
            if only_me:  # efekat i sjaj samo tamo gde si ti, pozadina ostaje prava
                person = segmenter.mask(frame, (w // 4, h // 4))
                soft_s = soft_s * person
                edge_s = edge_s * person
            soft = cv2.resize(soft_s, (w, h))
            glow = np.clip(cv2.resize(edge_s, (w, h)) * 3.0, 0, 1)
            # mesanje boja: cv2 radi brze od numpy na celom kadru
            soft3 = cv2.merge([soft, soft, soft])
            out = cv2.add(
                cv2.multiply(frame.astype(np.float32), 1.0 - soft3),
                cv2.multiply(styled.astype(np.float32), soft3),
            )
            tint = (255 * 0.6, 160 * 0.6, 255 * 0.6)  # roze/ljubicast sjaj na ivici
            out = cv2.add(out, cv2.merge([glow * tint[0], glow * tint[1], glow * tint[2]]))
            out = np.clip(out, 0, 255).astype(np.uint8)

        if vcam is not None:
            vcam.send(out)

        fps_n += 1
        if now - fps_t >= 1.0:
            fps, fps_n, fps_t = fps_n / (now - fps_t), 0, now

        if not args.no_preview:
            view = out.copy()
            if show_hud:  # HUD se vidi samo tebi, ne ide u Meet
                for g, pts, _ in gestures:
                    for x, y in pts.astype(int):
                        cv2.circle(view, (x, y), 3, (0, 255, 0), -1)
                    x, y = pts[0].astype(int)
                    cv2.putText(view, g, (x - 20, y + 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
                    if main_g is not None and g == main_g[0] and progress > 0:
                        c = tuple(main_g[1][9].astype(int))
                        cv2.ellipse(view, c, (40, 40), -90, 0, int(360 * progress), (0, 255, 255), 4)
                info = "stil: %s | %s | %.0f fps | AI %.0f ms | %s" % (
                    stylizer.name,
                    "samo ja" if only_me else "ceo kadar",
                    fps,
                    stylizer.ms,
                    "VIRTUELNA KAMERA" if vcam else "samo pregled",
                )
                cv2.rectangle(view, (0, 0), (w, 34), (0, 0, 0), -1)
                cv2.putText(view, info, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            cv2.imshow("Meet efekat (pregled)", view)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                stylizer.next()
                print("Stil:", stylizer.name)
            if key == ord("c"):
                mask[:] = 0
            if key == ord("f"):
                full_anim = (now, (w // 2, h // 2), 1 if mask.mean() < 0.95 else -1)
            if key == ord("p"):
                only_me = not only_me
                print("Efekat:", "samo na tebi" if only_me else "ceo kadar")
            if key == ord("h"):
                show_hud = not show_hud
            if key == ord("m"):
                mirror = not mirror
        elif vcam is not None:
            vcam.sleep_until_next_frame()

    stylizer.stop()
    tracker.lm.close()
    segmenter.close()
    cap.release()
    if vcam is not None:
        vcam.close()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
