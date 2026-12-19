from pathlib import Path
import cv2

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "images" / "prescriptions" / "raw"
ANON = ROOT / "data" / "images" / "prescriptions" / "anon"


def main():
    ANON.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in RAW.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if not files:
        print("Aucune image dans", RAW)
        return

    for p in files:
        out = ANON / (p.stem + ".png")
        if out.exists():
            continue

        img = cv2.imread(str(p))
        if img is None:
            print("Image illisible :", p.name)
            continue

        h, w = img.shape[:2]
        scale = min(1.0, 900 / h)
        shown = cv2.resize(img, None, fx=scale, fy=scale)

        print(f"\n{p.name} : dessine un rectangle sur une info personnelle, puis ENTRÉE.")
        print("Quand tout est masqué : appuie sur C (sans rectangle) pour terminer cette image.")

        while True:
            x, y, bw, bh = cv2.selectROI("Anonymisation", shown, showCrosshair=False)
            if bw == 0 or bh == 0:
                break
            cv2.rectangle(shown, (x, y), (x + bw, y + bh), (0, 0, 0), -1)
            X, Y, W, H = (int(v / scale) for v in (x, y, bw, bh))
            cv2.rectangle(img, (X, Y), (X + W, Y + H), (0, 0, 0), -1)

        cv2.imwrite(str(out), img)
        print("Enregistré :", out.name)

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()