import os
from PIL import Image
import imagehash
import numpy as np

# === CONFIG ===
IMAGES_DIR = "images"  # folder containing your images
HASH_SIZE = 32         # higher = more sensitive (default 8)
THRESHOLD = 0.99       # 0.99 = 99% similarity → consider same


# === HELPER FUNCTIONS ===

def prepare_image(path):
    """Convert image to grayscale, resize for consistent hashing."""
    return Image.open(path).convert("L").resize((512, 512))


def compute_hash(image):
    """Compute perceptual hash with given size."""
    return imagehash.phash(image, hash_size=HASH_SIZE)


def similarity(hash1, hash2):
    """Convert hash difference to similarity ratio (0–1)."""
    diff = hash1 - hash2
    return 1 - diff / len(hash1.hash)**2


def pixel_diff(img1, img2):
    """Pixel-level fallback for exact detection (optional)."""
    arr1 = np.array(img1.resize((256, 256)))
    arr2 = np.array(img2.resize((256, 256)))
    return np.mean(arr1 != arr2)


# === MAIN SCRIPT ===

def main():
    files = [
        os.path.join(IMAGES_DIR, f)
        for f in os.listdir(IMAGES_DIR)
        if f.lower().endswith((".jpg", ".jpeg", ".png"))
    ]

    if len(files) < 2:
        print("Need at least 2 images in the folder.")
        return

    # Load and hash all images
    hashes = {}
    for f in files:
        try:
            img = prepare_image(f)
            h = compute_hash(img)
            hashes[f] = h
        except Exception as e:
            print(f"❌ Failed to process {f}: {e}")

    print(f"\n=== Comparing {len(hashes)} images ===\n")

    # Compare each pair
    compared = set()
    for i, f1 in enumerate(files):
        for f2 in files[i+1:]:
            if (f1, f2) in compared or (f2, f1) in compared:
                continue
            compared.add((f1, f2))

            if f1 not in hashes or f2 not in hashes:
                continue

            sim = similarity(hashes[f1], hashes[f2])

            result = "✅ SAME" if sim >= THRESHOLD else "❌ DIFFERENT"
            print(f"{os.path.basename(f1)} vs {os.path.basename(f2)} → {sim*100:.2f}% → {result}")


if __name__ == "__main__":
    main()
